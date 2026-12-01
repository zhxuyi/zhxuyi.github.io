# 科研博客维护指南

1. 复制 `_templates/paper.md` 到 `_posts/YYYY-MM-DD-slug.md`，替换日期和论文元数据，填写笔记。
2. 使用 `reading_status`：`to-read`（待读）、`reading`（阅读中）、`read`（已读）、`reproduced`（已复现）。不要将仅阅读标为已复现。
3. 论文列表仅收录包含 `paper:` 元数据的文章；全文搜索与归档包含全部已发布文章。
4. 图片存入 `assets/images/论文简称/`，Markdown 使用 `![描述](/assets/images/论文简称/图.png)`。只发布有权公开的内容。
5. 数学公式使用行内 `$...$` 与独立行的 `$$...$$`；MathJax 使用固定版本 CDN，离线时可能无法渲染。
6. 本地检查：`bundle install`，然后 `bundle exec jekyll serve`。访问 localhost:4000。
7. 提交到 main 后，原有 GitHub Actions 自动构建部署。检查 Actions 是否成功。


## 论文原图规范

优先从有转载许可的论文原始 PDF 裁剪对应 Figure，保留坐标、图例和原始标注；按 Figure 编号、作者、原文链接与许可注明来源，不重绘实验图。仅原文缺少对应图示时才自行绘图并说明。

PICACHU 与 MX-like 的原图由 scripts/crop_paper_figures.py 在 GitHub Pages 构建时从公开 PDF 裁剪为 PNG，后续构建缓存这些图片。若希望本地预览，可先安装 PyMuPDF，再运行脚本，或使用 --picachu-pdf 和 --mx-like-pdf 指定本地 PDF。原图生成失败时构建会停止，以免上线失效的图片链接。
