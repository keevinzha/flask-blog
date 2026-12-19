# 猫窝

单一 Flask 应用。生产站点继续用原域名和 /blog/<slug>。文章页、编辑器和预览共享 Python Markdown 渲染器、正文样式和 MathJax。保留原始 Markdown，生成的 HTML 不回写。

## 小猫头像册

在 [后台 → 概览 → 页眉猫头](/admin/cats) 选择并保存头像，前后台页眉和 [小猫头像册](/playground/cats) 的当前标记会同步更新。浏览器标签页图标保持不变。猫头和首页文案分别保存在 `homepage_copy` 表的第 2 和第 1 条记录中，独立更新。首次选择前沿用圣诞猫。新增款式时在 `app/catalog.py` 的 `CAT_MARKS` 顶部登记并在 `app/templates/_cat.svg` 里绘制，保留旧款的标识和图形。

## 首页文案

在「后台 → 概览 → 首页文案」修改首页介绍和技术、投资、阅读三个板块的介绍。每段最多 160 个字符，按纯文本显示。保存后首页和对应板块页同步更新，留空后保存可恢复该项默认值。

## 写作

在正文中粘贴 Markdown、导入文件或手打 `# 文章标题` 后按回车，编辑器会将首个有效的一级标题移到标题栏。只移走这一行和紧随的一行空白，保留后续标题、小节和代码。已有标题优先，其次使用 YAML 的 `title`、一级标题，导入文件最后以文件名兜底。已有标题与一级标题不同时保留两者。导入后未修改标题和正文时，导出会还原原始标题行。

1. 在「后台 → 文章」选「新建文章」或「导入 Markdown」。导入时再点一次文件选择按钮，也可以直接拖入 .md。新文章可以先空着板块。稳定登录后，输入暂停约 2 秒自动保存，持续输入每 15 秒尝试一次，⌘/Ctrl + S 可立即保存。在「文章管理」按全部、草稿或已发布筛选，点「编辑」继续写作。每篇文章只显示一次，已发布文章的后续草稿标为「有未发布修改」。删除草稿会同时删除其历史版本。

   自动同步只更新一份最新草稿。点击「保存」或按 ⌘/Ctrl + S 可将它保留为历史版本。连续保存相同内容不会生成重复记录。导入、发布和恢复会单独记录。导入替换或恢复会覆盖未手动保留的最新草稿，需要保留时请先点击「保存」。旧版无法区分手动保存和自动同步，原记录可在「历史版本 → 旧版保存记录」中查看和恢复。

2. 在「文章属性」选择主板块、分组、分类、标签及关联书籍。书籍可多选，书目状态从「书籍管理」修改。书架只显示已发布的关联笔记。新专题先在「专题管理」建立，再在文章中选择投资和该专题，章节顺序填数字。不填序号的文章按发布日期正序接在编号章节之后。观点变化可在正文末尾自行添加带日期的小节。
3. 编辑器支持纯文本、分栏、预览。点击「保存」后核对预览，再点击「发布」或「更新已发布文章」并确认版本。公开网址首次发布后固定。自动保存不会撤回或更新已发布文章。只有首次编辑该文章并保存草稿的管理员可继续修改该草稿。
4. 离开 Mac 前先把 Typora 最新文件导入后台，确认「已同步」。换设备登录同一账户即可继续。回到 Mac 先选「更多 → 导出 Markdown」再用 Typora 打开。未编辑时保留 UTF-8 原始字节，正文经浏览器编辑后换行可能变成 LF。导出不新增或重排 YAML，站内属性单独存放。未同步时可下载本机副本。电脑上的文件不会被自动监听。
5. 交回新稿时在原文章中用「更多 → 从文件更新」，比较正文、图片引用和属性后确认。只映射 title、section、summary。遇到冲突可下载本地稿、另存副本、采用服务器版本或手动合并。合并保留本机属性，请核对并移除合并标记。历史恢复会新增私有版本。离线可在已打开页面写字，重连后检查版本，重新登录或重新打开同一编辑网址时可确认载入本机恢复稿。未上传的图片文件需重新选择。
6. 拖入图片、粘贴截图或点「图片」选图。已有图片链接不自动上传。仅支持可解码的 PNG、JPEG、GIF、WebP，每张不超过 10 MB、3600 万像素。看到上传失败可重试或移除。公开图床上的图片可能被持有网址的人访问。正文导入上限为 2 MB，现有 MySQL TEXT 公开正文上限为 65535 字节，超限时保留草稿并提示。
7. 在 app/catalog.py 的 TOOLS 维护已公开工具的名称、说明、原路径、排序、可选 image 和关联文章 slug。RELATED 可按文章 ID 配置优先推荐 ID 列表。仅显示相同板块已公开的推荐。

## 运行和验证

Python 3.10 及以上，Node/npm 仅用于安装本地前端资源。生产沿用原有 Flask、MySQL、Redis 和 Gunicorn 启动方式。应用从环境读取 SECRET_KEY、DATABASE_URL、REDIS_URL 和 FLASK_CONFIG。Google Books 自动填充在服务器端读取 GOOGLE_BOOKS_API_KEY。

~~~sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm ci --ignore-scripts
python -m pytest -q
python -m tests.browser_flow
python -m compileall -q app migrations
ruff check --select F app tests
~~~

浏览器测试用 OpenSSL 生成临时证书，使用本机 Chrome、临时账户和临时 SQLite 验证 HTTPS 下的编辑与保存。只在本机有旧版公开 SQLite 快照 instance/baseline.db 时运行 python -m tests.check_snapshot，测试仅在临时副本执行。公开快照、密码、截图和测试库都在 Git 忽略的 instance 下。

本次本地预览可在项目根目录重启，端口已占用时直接访问已有实例。

~~~sh
source instance/env
gunicorn -w 2 -b 127.0.0.1:5187 run:app
~~~

本机预览关闭线上 Waline 客户端，避免测试评论进入真实站点。真实域名继续使用原评论服务和文章路径。生产需要把 /assets/ 路由交给 Flask，或等效映射 MathJax 的 es5 目录与 Rough.js 文件。不要公开 instance、.env、node_modules 根目录或项目源文件。

## 对象存储

上传时直接从服务进程环境读取 COS_SECRET_ID 和 COS_SECRET_KEY。生产服务由 Supervisor 的 flask_blog 配置注入，配置文件仅 root 可读写。不要把密钥写进项目、前端、命令行参数或 Markdown。轮换时请在服务器更新服务环境并仅重载 flask_blog，验证成功后撤销旧密钥。

新图默认使用 COS_BUCKET=blog-server-1259594793、COS_REGION=ap-nanjing、COS_PREFIX=images/。COS_DOMAIN 默认为 https://img.keevinzha.com，生产服务从环境变量读取域名和前缀。新图写入 Markdown 的地址为 `https://img.keevinzha.com/images/<随机文件名>.<扩展名>`。仅授予 images/ 下新增对象所需权限，不修改桶权限。新对象名随机生成，旧文章链接保持原样，不上传已有 URL，不使用短期签名作为正文链接。未配置密钥时仍能编辑、保存、预览和导出已有图文。

## 数据迁移与回退

运行 `flask --app run db upgrade b72ae9016d43` 升级到书架版本。版本 b72ae9016d43 在 books 新增可空列 finished_year。新书默认为在读，切换到已读完时按北京时间记录当年，也可以在编辑页指定往年。切回在读会清空年份。迁移本身不猜测旧书年份，本站部署时单独将已确认的已读书目补为 2026 年。已保存年份时请保留该列，仅回退应用。

版本 28d137e65c4a 新增 homepage_copy 表。尚未保存文案时沿用原始介绍。回退应用时保留该表，已保存数据会阻止降级删除。

原库版本为 1ccea247d32d。新增结构版本 c382ba7f820d，含 articles.section、articles.topic、article_books、drafts、draft_revisions。公共读取源为 articles，草稿通过递增的同步序号检测冲突，仅最新草稿可被后续同步替换。首次修改旧文时先留存原稿。app/classification.json 用作一次性原路径匹配清单，app/migration.py 校验书目、章节、内容与日期，不会修改原分类或根据标题重建 slug。

先在隔离库演练。上线前另备份当前应用、依赖、数据库和存储配置，暂停写操作，核对连接目标和备份可恢复性。以下命令针对已有原库或其副本，不能对空库直接套用旧站数据清单。

~~~sh
flask --app run db current
flask --app run db upgrade b72ae9016d43
flask --app run classify
flask --app run classify --apply
flask --app run classify
~~~

首次 classify 输出逐条差异，并在 instance 写入公开路径、内容哈希和书目快照。核对未匹配路径、书目及冲突后再应用。有错误会回滚归类事务。最后一次应为零变更。迁移完成后书籍笔记以文章内的关联为准，旧书目关联列只留作原始依据。后续日常发布无需重新导入初始映射。

回退时先暂停写入，另存当前数据库和最近草稿。将应用切回已验证的旧版本及旧依赖，保留新增列和表。原应用不会读新草稿，回退期间请暂停使用旧后台写作。仅当尚无任何新增元数据、书籍关系或草稿时，可在备份副本验证 flask --app run db downgrade 1ccea247d32d。迁移会阻止删除含写作或归类数据的扩展结构。若需恢复原章节序号，按迁移前快照逐项核对受影响的文章，只撤回本次补填且作者未再修改的值。不要用整库旧备份覆盖后来写入。
