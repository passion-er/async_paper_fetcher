# async_paper_fetcher

异步批量获取 arXiv 论文元数据的命令行工具。

---

## 功能特性
- 支持从 csv/txt 读取 arXiv ID 列表
- 并发获取论文标题、摘要、作者、发表日期
- 输出 JSON 文件，同时控制台打印简要信息
- 灵活的配置管理（YAML + 环境变量）
- 完整的日志记录（文件 + 控制台）
- 类型注解完善，代码规范

---

## 安装
```bash
git clone <repo>
cd async_paper_fetcher
pip install -r requirements.txt
```

---

## 使用实例

### 1. 使用示例 ID
```bash
python async_paper_fetcher.py
```

### 2.  指定输入文件、输出文件和并发数
```bash
python async_paper_fetcher.py -i ids.txt -o my_papers.json -c 10
```

### 3.  开启调试日志并保存到文件
```bash 
python async_paper_fetcher.py -i ids.txt --log-file fetch.log -v
```

## 配置
```
   配置文件 config.yaml（可选）：`
arxiv:
  api_url: "https://export.arxiv.org/api/query"
  timeout: 10.0
  max_concurrency: 10
```

## 项目架构
- fetch_paper_metadata：单篇论文获取（含异常处理）
- fetch_papers：并发控制器
- read_ids_from_file：智能解析输入文件
- write_results_async：异步写入 JSON
- 配置管理：pydantic-settings + YAML
- 日志：logging 模块

## 依赖
- httpx
- aiofiles
- pydantic-settings
- pyyaml

---

## 代码质量检查清单

| 检查项            | 状态                                     |
|:---------------|:---------------------------------------|
| 类型注解完整         | ✅ 所有函数参数和返回值均有注解                       |
| 异常处理到位         | ✅ 捕获 HTTP 错误、超时、XML 解析错误、通用异常          |
| 函数长度合理         | ✅ 最长函数约 40 行，职责单一                      |
| 无 PyCharm 黄色警告 | ✅ 使用 `Any` 处理动态类型，`# type: ignore` 未出现 |
| 日志替代 print     | ✅ 除控制台摘要外，全部使用 logging                 |
| 配置外部化          | ✅ 通过 YAML + pydantic-settings 管理       |
| 命令行参数          | ✅ argparse 支持输入/输出/并发数/日志              |

---

##  后续扩展建议

- 支持从多个来源读取 ID（如数据库、REST API）
- 增加重试机制（`tenacity` 库）
- 支持增量更新（检查已有 JSON，跳过已获取的 ID）
- 增加输出格式选项（CSV、Parquet）

---

## 许可证

MIT

