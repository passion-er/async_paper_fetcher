#!/usr/bin/env python3
"""
异步批量获取 arXiv 论文元数据
"""

import asyncio
import argparse
import csv
import json
import logging
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Any
import xml.etree.ElementTree as ET

import httpx
import aiofiles
import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings,SettingsConfigDict


# ---------- 配置管理 ----------
class ArxivConfig(BaseModel):
    api_url: str = "https://export.arxiv.org/api/query"
    timeout: float = 10.0
    max_concurrency: int = 10


class Settings(BaseSettings):
    arxiv: ArxivConfig = Field(default_factory=ArxivConfig)

    model_config = SettingsConfigDict(
        # 从 YAML 文件加载（如果存在）
        env_file = ".env",
        extra = "ignore"
                 )

    @classmethod
    def from_yaml(cls, path: Path = Path("config.yaml")) -> "Settings":
        """从 YAML 文件加载配置，如果文件不存在则使用默认值"""
        if path.exists():
            with open(path, "r") as f:
                data = yaml.safe_load(f)
            return cls(**data)
        return cls()


# ---------- 日志配置 ----------
def setup_logging(log_file: Optional[Path] = None, verbose: bool = False):
    """配置日志输出到控制台和文件"""
    level = logging.DEBUG if verbose else logging.INFO
    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=handlers,
    )
    return logging.getLogger("paper_fetcher")


# ---------- arXiv API 交互 ----------
async def fetch_paper_metadata(
    client: httpx.AsyncClient,
    arxiv_id: str,
    config: ArxivConfig,
) -> Dict[str, Any]:
    """
    异步获取单篇论文的元数据。
    返回字典，包含 id, title, summary, authors, published, 或 error。
    """
    url = f"{config.api_url}?id_list={arxiv_id}"
    logger = logging.getLogger("paper_fetcher")

    try:
        resp = await client.get(url, timeout=config.timeout)
        resp.raise_for_status()

        # 解析 XML
        root = ET.fromstring(resp.text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        entry = root.find("atom:entry", ns)

        if entry is None:
            return {"id": arxiv_id, "error": "Invalid ID (no entry found)"}

        # 提取字段
        def get_text(tag: str, default: str = "") -> str:
            elem = entry.find(f"atom:{tag}", ns)
            if elem is not None and elem.text:
                return elem.text.strip()
            return default

        title = get_text("title", "No title")
        summary = get_text("summary", "No summary")
        published = get_text("published", "")
        authors = []
        for author_elem in entry.findall("atom:author", ns):
            name_elem = author_elem.find("atom:name", ns)
            if name_elem is not None and name_elem.text:
                authors.append(name_elem.text.strip())
        authors_str = ", ".join(authors) if authors else "Unknown"

        return {
            "id": arxiv_id,
            "title": title,
            "summary": summary,
            "authors": authors_str,
            "published": published,
        }

    except httpx.HTTPStatusError as e:
        error_msg = f"HTTP {e.response.status_code}"
        if e.response.status_code == 404:
            error_msg = "404 Not Found"
        logger.warning(f"ID {arxiv_id}: {error_msg}")
        return {"id": arxiv_id, "error": error_msg}
    except httpx.TimeoutException:
        logger.warning(f"ID {arxiv_id}: Request timeout")
        return {"id": arxiv_id, "error": "Request timeout"}
    except ET.ParseError:
        logger.error(f"ID {arxiv_id}: Invalid XML response")
        return {"id": arxiv_id, "error": "Invalid XML"}
    except Exception as e:
        logger.exception(f"ID {arxiv_id}: Unexpected error: {e}")
        return {"id": arxiv_id, "error": f"Unexpected error: {e}"}


# ---------- 并发控制器 ----------
async def fetch_papers(
    ids: List[str],
    config: ArxivConfig,
    semaphore: Optional[asyncio.Semaphore] = None,
) -> List[Dict[str, Any]]:
    """
    并发获取所有论文元数据。
    如果提供 semaphore，则限制并发数量。
    """
    async with httpx.AsyncClient() as client:
        tasks = []
        for paper_id in ids:
            if semaphore:
                async with semaphore:
                    tasks.append(fetch_paper_metadata(client, paper_id, config))
            else:
                tasks.append(fetch_paper_metadata(client, paper_id, config))
        results = await asyncio.gather(*tasks)
        return results


# ---------- 读写文件 ----------
def read_ids_from_file(file_path: Path) -> List[str]:
    """
    从文件读取 arXiv ID 列表。
    支持 CSV（必须有 'id' 列）或纯文本（每行一个 ID）。
    """
    ids = []
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()
        # 尝试按 CSV 解析
        try:
            reader = csv.DictReader(content.splitlines())
            if "id" in reader.fieldnames:
                for row in reader:
                    if row["id"].strip():
                        ids.append(row["id"].strip())
                return ids
        except Exception:
            pass
        # 否则按行读取
        for line in content.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                ids.append(line)
    return ids


async def write_results_async(results: List[Dict[str, Any]], output_path: Path):
    """异步将结果写入 JSON 文件"""
    async with aiofiles.open(output_path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(results, indent=2, ensure_ascii=False))
    logging.getLogger("paper_fetcher").info(f"Results saved to {output_path}")


# ---------- 主程序 ----------
async def main():
    parser = argparse.ArgumentParser(description="Async arXiv paper fetcher")
    parser.add_argument(
        "-i", "--input", type=Path, help="Input file (CSV or plain text, one ID per line)"
    )
    parser.add_argument(
        "-o", "--output", type=Path, default=Path("papers.json"), help="Output JSON file"
    )
    parser.add_argument(
        "-c", "--concurrency", type=int, default=10, help="Maximum concurrent requests"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable debug logging"
    )
    parser.add_argument(
        "--log-file", type=Path, help="Log to file (in addition to console)"
    )
    args = parser.parse_args()

    # 加载配置
    settings = Settings.from_yaml()
    config = settings.arxiv
    # 命令行并发数覆盖配置
    if args.concurrency:
        config.max_concurrency = args.concurrency

    # 设置日志
    logger = setup_logging(log_file=args.log_file, verbose=args.verbose)

    # 读取 ID 列表
    ids = []
    if args.input and args.input.exists():
        ids = read_ids_from_file(args.input)
    else:
        # 如果没有输入文件，使用硬编码示例
        logger.info("No input file provided, using example IDs")
        ids = [
            "1701.00001",
            "1701.00002",
            "1701.00003",
            "1701.00004",
            "1701.00005",
        ]

    if not ids:
        logger.error("No IDs to process")
        sys.exit(1)

    logger.info(f"Starting fetch for {len(ids)} papers, concurrency={config.max_concurrency}")

    # 并发控制
    sem = asyncio.Semaphore(config.max_concurrency)

    start = time.perf_counter()
    results = await fetch_papers(ids, config, sem)
    elapsed = time.perf_counter() - start

    # 统计
    success = sum(1 for r in results if "error" not in r)
    failed = len(results) - success
    logger.info(f"Completed in {elapsed:.2f}s: {success} succeeded, {failed} failed")

    # 控制台打印摘要
    for r in results:
        if "error" in r:
            print(f"❌ {r['id']}: {r['error']}")
        else:
            print(f"✅ {r['id']}: {r['title'][:60]}...")

    # 写入 JSON
    await write_results_async(results, args.output)


if __name__ == "__main__":
    asyncio.run(main())