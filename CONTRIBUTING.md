# 科研博客维护指南

1. 复制 `_templates/paper.md` 到 `_posts/YYYY-MM-DD-slug.md`，替换日期和论文元数据，填写笔记。
2. 使用 `reading_status`：`to-read`（待读）、`reading`（阅读中）、`read`（已读）、`reproduced`（已复现）。不要将仅阅读标为已复现。
3. 论文列表仅收录包含 `paper:` 元数据的文章；全文搜索与归档包含全部已发布文章。
4. 图片存入 `assets/images/论文简称/`，Markdown 使用 `![描述](/assets/images/论文简称/图.png)`。只发布有权公开的内容。
5. 数学公式使用行内 `$...$` 与独立行的 `$$...$$`；MathJax 使用固定版本 CDN，离线时可能无法渲染。
6. 本地检查：`bundle install`，然后 `bundle exec jekyll serve`。访问 localhost:4000。
7. 提交到 main 后，原有 GitHub Actions 自动构建部署。检查 Actions 是否成功。

Roofline 原始 Markdown 与图片保留在原路径；发布副本日期为迁移日期。旧文章没有被重分类。
