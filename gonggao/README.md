# CNInfo 公告爬虫 Demo

一个最小可用的 Python `requests` 版 Demo，用于抓取巨潮资讯网指定上市公司的公告列表，并导出为 `CSV` 和 `Excel`。

目标站点：<https://www.cninfo.com.cn/>

这个 Demo 的思路是直接复现前端公告接口 `POST /new/hisAnnouncement/query`，不优先依赖 Selenium / Playwright。

## 功能

- 输入股票代码，例如 `300750`
- 默认以“今天”为截止日期
- 先抓取近 3 个月
- 如果近 3 个月无结果，自动扩展到近 6 个月
- 自动分页抓取全部结果
- 提取以下字段：
  - 股票代码
  - 股票简称
  - 公告标题
  - 公告时间
  - 公告类型
  - `announcementId`
  - `adjunctUrl`
  - PDF 完整链接
- 导出 `CSV` 和 `Excel`
- 内置 `User-Agent`、`Referer`、`Origin`、重试、超时、随机 sleep

## 安装

```bash
pip install -r requirements.txt
```

## 用法

最简单的方式：

```bash
python crawl_cninfo.py 300750
```

指定截止日期：

```bash
python crawl_cninfo.py 300750 --end-date 2026-05-26
```

指定输出目录和超时：

```bash
python crawl_cninfo.py 300750 --output-dir output --timeout 20
```

运行成功后，会在输出目录生成类似文件：

- `cninfo_300750_2026-02-26_to_2026-05-26.csv`
- `cninfo_300750_2026-02-26_to_2026-05-26.xlsx`

## 说明

- 脚本默认按股票代码前缀推断市场：
  - `600/601/603/605/688/689/900` 视为沪市
  - 其他常见 A 股代码默认按深市处理
- 为了提升兼容性，脚本会尝试从巨潮的股票清单接口解析 `orgId`，并把 `stock` 参数拼成 `股票代码,orgId`；如果辅助接口失败，会自动退回只传股票代码。
- 巨潮资讯前端接口偶尔会调整字段、风控或参数要求；这个 Demo 尽量保持“最小可用”，如果后续接口变化，优先检查请求头和表单参数。

## 可能的后续增强

- 增加按公告标题关键词过滤
- 增加 PDF 下载
- 支持批量股票代码输入
- 补充单元测试和更细的异常分类
