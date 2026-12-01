# pixiv 按 tag 抓原图

单文件脚本 `pixiv_dl.py`，只依赖 `requests`。`curl_cffi` 可选（过 Cloudflare 更稳），`ffmpeg` 可选（动图合成 mp4）。

**当前状态**：`cookies.txt` 已配置并验证通过（登录态正常，R-18 已开启），可直接使用。

> 不知道写哪个 tag？看 **[TAGS_JP.md](TAGS_JP.md)** —— 60+ 个常用日文 tag 按分类列好，每个都带实测命中数。`tags.txt` 已经是按那份表配好的模板，双击 `run_batch.bat` 就能跑。

## 快速开始

```powershell
cd pixiv_tag_dl

# 按 tag 抓 10 页（约 600 条）
python pixiv_dl.py -t オリジナル -p 10

# 先预览，不落盘
python pixiv_dl.py -t オリジナル -p 2 --dry-run
```

输出：`pixiv_out\<tag>\<作者>\<作品ID>_p<页码>.<ext>`

## 常用命令

```powershell
# 完全匹配 tag（不是模糊搜索）
python pixiv_dl.py -t 女の子 --exact -p 5

# 只要 1000 收藏以上
python pixiv_dl.py -t 風景 --min-bookmarks 1000 -p 5

# 只要 R-18
python pixiv_dl.py -t R-18 --mode r18 --exact -p 10

# R-18 按年切片（突破 1000 页上限）
python pixiv_dl.py -t R-18 --mode r18 --exact --since 2024-01-01 --until 2024-12-31 -p 50

# 必须同时带多个 tag
python pixiv_dl.py -t オリジナル --require-tags R-18 女の子

# 直接粘 tags 页面 URL，blt/mode/exact 自动继承
python pixiv_dl.py --tag "https://www.pixiv.net/tags/風景/artworks?blt=500&mode=all"

# 换输出目录
python pixiv_dl.py -t 女の子 -p 5 -o D:\图片\pixiv

# 动图：存 zip + 帧表，有 ffmpeg 时合成 mp4
python pixiv_dl.py -t うごイラ --ugoira --ffmpeg -p 3

# 只抓 5 个作品就停（测试用）
python pixiv_dl.py -t オリジナル -p 1 --max-items 5
```

## 参数

| 参数 | 说明 |
|---|---|
| `-t/--tag` | tag 名或 tags 页面 URL，**必填** |
| `-o/--out` | 输出根目录，默认 `pixiv_out` |
| `-p/--pages` | 最多翻几页，每页约 60 条 |
| `--mode` | `all` 含 R18（默认）/ `safe` 全年龄 / `r18` 仅 R18 |
| `--order` | `date_d` 最新（默认）/ `date` 最旧 / `popular_d` 热度（需会员） |
| `--exact` | tag 完全一致（`s_tag_full`），不加是模糊匹配 |
| `--min-bookmarks` | 收藏数下限，服务端过滤 |
| `--since` / `--until` | 日期范围 `YYYY-MM-DD` |
| `--require-tags` | 必须同时含有的 tag，空格分隔 |
| `--min-pages` | 作品最少页数，`100` = 只抓超过 100 页的长篇 |
| `--max-pages` | 作品最多页数，用来排除长篇 |
| `--max-items` | 本次最多处理几个作品，0=不限 |
| `--cookie` | cookie 文件，默认 `./cookies.txt` |
| `--db` | 去重库，默认 `seen.sqlite3` |
| `--no-db` | 关闭去重（测试时用） |
| `--proxy` | 代理地址；系统代理已开时不用加 |
| `--delay-min` / `--delay-max` | 单作品间隔秒，默认 0.8~1.8 |
| `--ugoira` / `--ffmpeg` | 动图 zip / 合成 mp4 |
| `--dry-run` | 只打印，不下载（不会写入去重库，可反复预览） |

## 按作品页数筛选

pixiv 服务端不支持按页数过滤，只能本地筛——搜索结果里每条自带 `pageCount`，脚本按它判断，不用额外请求。

```powershell
# 只要超过 100 页的作品
python pixiv_dl.py -t 漫画 --min-pages 100 -p 50

# 100~150 页之间
python pixiv_dl.py -t 漫画 --min-pages 100 --max-pages 150 -p 50

# 排除长篇，只要短篇
python pixiv_dl.py -t 漫画 --max-pages 10 -p 5
```

**要有心理准备**：100 页以上的作品很稀有，实测命中率约 1%。

| tag | 取样 | ≥50 页 | ≥100 页 |
|---|---|---|---|
| 漫画 | 300 条 | 10 | 3 |
| オリジナル | 297 条 | 6 | 1 |
| イラスト | 300 条 | 1 | 0 |

也就是说 `-p 8`（480 条）大概只能捞到 5 个。想凑够量得 `-p 100` 往上，或者按年切片。跑的时候会打印 `因页数不符跳过 N 个作品`，看得到筛选比例。

另外这类作品下载成本高：一个 100 页作品就是 100+ 张原图，5 个作品实测 738 张。


## 批量抓取

编辑 `tags.txt`，每行一个任务（现成模板已按 TAGS_JP.md 配好，直接双击就行）：

```
# tag | mode | exact(1/0) | min_bookmarks | pages | min_pages(可选)
オリジナル | all | 0 | 0 | 5
女の子      | all | 1 | 1000 | 10
R-18       | r18 | 1 | 500  | 10
漫画        | all | 1 | 0    | 50  | 100
```

`min_pages` 可省略，填了 100 就是只要超过 100 页的长篇。

然后：

```powershell
.\run_batch.bat              # 按 tags.txt 跑（双击也行）
.\run_batch.bat -DryRun      # 预览
.\run_batch.bat -Pages 3     # 全部覆盖成 3 页
```

`.bat` 内部用 `-ExecutionPolicy Bypass` 调 `run_batch.ps1`，绕开本机默认禁止运行脚本的限制。日志落在 `logs\batch_<时间>.log`。中断后直接重跑，`seen.sqlite3` 会跳过已下载的作品。

## 全量抓某个 tag

```powershell
2015..2025 | ForEach-Object {
    python pixiv_dl.py -t R-18 --mode r18 --exact `
        --since "$_-01-01" --until "$_-12-31" -p 50
}
```

## 输出结构

```
pixiv_tag_dl\
├─ pixiv_out\
│  └─ オリジナル\           ← tag（空格换下划线）
│     └─ TheProtagonists\   ← 作者
│        └─ 152708493_p0.png
├─ seen.sqlite3             ← 已下载作品ID，删掉=全部重下
├─ cookies.txt              ← 登录态
├─ tags.txt                 ← 批量清单（已按 TAGS_JP.md 配好模板）
├─ TAGS_JP.md               ← 常用日文 tag 字典，含实测命中数
├─ run_batch.bat            ← 批量执行器（双击即用）
├─ run_batch.ps1            ← 上者的实际逻辑
└─ logs\                    ← 批量日志
```

动图会多出 `<id>_ugoira.zip` 和 `<id>_ugoira_frames.json`，加 `--ffmpeg` 再多个 `.mp4`。

## 维护

**cookie 什么时候要换**：搜索开始返回空、提示未登录、`--mode r18` 没结果、或出现 403。重新从浏览器「网络 → 请求标头 → Cookie」复制 `PHPSESSID` 和 `device_token` 覆盖 `cookies.txt` 即可。

`cf_clearance` 和 `__cf_bm` 会过期（30 分钟~几小时），且绑定 UA 和出口 IP，换代理节点后失效。实测只带 `PHPSESSID` + `device_token` 也能正常工作，这两个才是主力。

**换机器/换代理后**先验证登录态：

```powershell
python -c "import types;from pixiv_dl import make_session;s,k=make_session(types.SimpleNamespace(cookie='cookies.txt',proxy=None,no_impersonate=True));r=s.get('https://www.pixiv.net/ajax/user/self',timeout=30);print(r.status_code, r.text[:120])"
```

看到 `"userData":{"id":...` 就是好的。

## 故障对照

| 现象 | 原因 | 处理 |
|---|---|---|
| `getaddrinfo failed` | DNS 污染 / 代理没开 | 开系统代理或 TUN，或用 `--proxy` |
| 搜索返回空、`error:true` | cookie 失效 | 重取 `PHPSESSID` |
| 接口 403 / 返回 HTML | Cloudflare 拦 TLS 指纹 | `pip install curl_cffi`；或删掉过期的 `cf_clearance` |
| 下载 403 | 缺 Referer | 脚本已内置，自己改代码时别丢 |
| R-18 搜不到 | 账号没开 R-18 显示 | 设置里开「閲覧制限R-18」，`--mode` 别写 `safe` |
| 只有缩略图 | 用了搜索结果的 `url` 字段 | 脚本已改用 `/ajax/illust/{id}/pages` |
| 429 频繁 | 请求过快 | 调大 `--delay-min/--delay-max` |
| 翻页到不了底 | `p` 约 1000 页封顶 | 用 `--since/--until` 按年/月切片 |
| 中文 tag 搜不到 | tag 以日文为准 | 用日文原名，或 `--tag` 粘 URL |
| 目录名报错 | 作者名含 `/ : *` | 脚本已净化 |
