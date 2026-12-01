# pixiv 按 tag 抓原图

单文件脚本 `pixiv_dl.py`，只依赖 `requests`。`curl_cffi` 可选（过 Cloudflare 更稳），`ffmpeg` 可选（动图合成 mp4）。

绑好 cookie 才能抓 R-18、才能稳定翻页；不绑只能看到全年龄内容的一小部分。

> 不知道写哪个 tag？看 **[TAGS_JP.md](TAGS_JP.md)** —— 60+ 个常用日文 tag 按分类列好，每个都带实测命中数。`tags.txt` 已经是按那份表配好的模板，双击 `run_batch.bat` 就能跑。

---

## 三步跑起来

```powershell
# 1. 装依赖
pip install requests

# 2. 绑定 cookie（见下一章，约 5 分钟）
#    把 PHPSESSID 和 device_token 写进 cookies.txt

# 3. 开跑
python pixiv_dl.py -t オリジナル -p 10
```

输出在 `pixiv_out\<tag>\<作者>\<作品ID>_p<页码>.<ext>`。

---

## 先确认能连上 pixiv

国内网络直连 `www.pixiv.net` 是不通的，跑脚本前先确认网络这一层没问题。

```powershell
# 通不通，一行看结果
(Invoke-WebRequest -Uri https://www.pixiv.net -Method Head -TimeoutSec 10 -UseBasicParsing).StatusCode
```

返回 `200` 就通了。如果是超时或连接失败，先解决代理，后面都跑不动。

代理有三种情况，对脚本的影响不一样：

| 你的代理形态 | 脚本能不能用 | 怎么配 |
|---|---|---|
| 系统代理 / TUN 模式 | 能，自动继承 | 什么都不用加 |
| 只有浏览器插件（SwitchyOmega 之类） | **不能**，脚本感知不到 | 必须加 `--proxy` |
| 完全没开 | 不能 | 先开代理 |

`--proxy` 的写法：

```powershell
python pixiv_dl.py -t オリジナル --proxy http://127.0.0.1:7890 -p 5
```

端口换成你自己代理软件的实际端口（Clash 常见 `7890`，V2rayN 常见 `10808`）。

报错 `getaddrinfo failed` 是 DNS 被污染，`WinError 10060` 是连不上，`WinError 10061` 是代理端口没开——三种都指向同一个原因：代理这一层没通。

## 绑定 cookie

这是唯一必须手动做的配置。

pixiv 的搜索接口对未登录用户只返回全年龄内容的一部分，R-18 完全搜不到。登录态由 `PHPSESSID` 这个 cookie 维持，把它交给脚本就等于让脚本以你的身份请求。

### 第一步：浏览器登录

用 Chrome / Edge / Firefox 打开 <https://www.pixiv.net> 登录。

顺手把 R-18 显示打开，否则后面搜到了也看不到：

```
设置 → 閲覧制限 → 把「R-18」「R-18G」都勾上 → 保存
```

### 第二步：复制 Cookie

#### 方法 A：应用面板（推荐，最不容易出错）

1. 在 pixiv 页面按 `F12` 打开开发者工具
2. 顶部切到 **应用**（Chrome/Edge）或 **存储**（Firefox）
3. 左侧栏 → **Cookie** → 点 `https://www.pixiv.net`
4. 右侧列表里找这两行，双击 **值**（Value）那一列，全选复制：

   | Name | 说明 |
   |---|---|
   | `PHPSESSID` | 登录凭证，必取 |
   | `device_token` | 设备标识，必取 |

#### 方法 B：网络面板（一次复制全部）

1. `F12` → **网络**（Network）标签
2. 按 `F5` 刷新页面
3. 点列表最上面那条 `www.pixiv.net`（类型 document）
4. 右侧 **标头**（Headers）→ 往下拉找到 **请求标头**（Request Headers）
5. 找到 `cookie:` 那一行，右键 → **复制值**

> **PHPSESSID 是 HttpOnly 的**，在控制台敲 `document.cookie` 读不到它。必须用上面两个面板之一。

### 第三步：写入 cookies.txt

在脚本同级目录建 `cookies.txt`，最简单的格式是**一行一个 `键=值`**：

```
PHPSESSID=69635445_AbCdEfGhIjKlMnOpQrStUvWxYz1234567
device_token=3f8835c02795a1b2c3d4e5f60718293a
```

脚本同时认 Netscape 格式（浏览器插件导出的那种 tab 分隔文本），两种混着写也行。

**如果复制到的是整行 `Cookie: a=b; c=d`**，别手动删前缀，用这条命令一键转换：

```powershell
# 把冒号后面那串贴进单引号里
'Cookie: PHPSESSID=xxx; device_token=yyy' -replace '^Cookie:\s*','' -split ';\s*' |
  Where-Object { $_ } | Set-Content cookies.txt -Encoding utf8
```

也可以用记事本直接编辑，但**存成 UTF-8 无 BOM**，别用 Word。

### 第四步：验证

分两步，先本地、再联网。本地这步不联网，能立刻告诉你文件写对了没有：

```powershell
python -c "from pixiv_dl import load_cookies;c=load_cookies('cookies.txt');print('解析到',len(c),'个字段:',list(c))"
```

输出类似 `解析到 2 个字段: ['PHPSESSID', 'device_token']` 就对了。如果只有 1 个、或者字段名长得像 `Cookie: PHPSESSID`，说明格式写错了，回第三步重来。

第二步联网确认登录态（**前提是代理已经通了**）：

```powershell
python -c "import types;from pixiv_dl import make_session;s,k=make_session(types.SimpleNamespace(cookie='cookies.txt',proxy=None,no_impersonate=True));r=s.get('https://www.pixiv.net/ajax/user/self',timeout=30);print(r.status_code,r.text[:120])"
```

返回里出现 `{"error":false,"body":{"userData":{"id":...` 就说明登录成功了。

想看 R-18 权限是否打开，看返回里的 `"xRestrict"`：`1` 表示已开，`0` 表示没开。

再跑一次预览确认整条链路：

```powershell
python pixiv_dl.py -t オリジナル --mode r18 --exact --dry-run -p 1
```

能列出作品就说明从网络到 cookie 全部通了。

### 四个字段各管什么

| 字段 | 作用 | 有效期 |
|---|---|---|
| `PHPSESSID` | 登录态本身，**最关键** | 长期，改密码或主动退出登录才失效 |
| `device_token` | 设备标识，pixiv 用它认设备 | 长期 |
| `cf_clearance` | Cloudflare 人机验证通过凭证 | 30 分钟～几小时，**绑 IP 和 UA** |
| `__cf_bm` | Cloudflare 机器人管理 | 约 30 分钟 |

**只写前两个就可以正常工作。** 后两个是可选加速项，但它们绑定出口 IP，换代理节点后立刻失效，反而可能触发验证——拿不准就别写。

其余 cookie（`_ga`、`_ga_*`、`__utma`、`__utmz`、`p_ab_id`、`p_ab_id_2`、`privacy_policy_*`、`first_visit_datetime`、`a_type`、`b_type`、`c_type`、`__gads`、`_gcl_au` 等）都是统计埋点和 A/B 测试用的，写进去没有作用。

### 什么时候需要重新绑

出现下面任一情况，重走一遍第二步、覆盖 `cookies.txt`：

- 搜索返回 `{"error":true}`，或结果永远是空列表
- 日志提示未登录 / 只能搜到全年龄内容
- 加了 `--mode r18` 却一条都搜不到
- 下载图片返回 403

`PHPSESSID` 一般能用很久；`cf_clearance` 几个小时就要换。

### 常见错误

| 症状 | 原因 | 处理 |
|---|---|---|
| 提示「cookie 文件不存在」 | 文件名不是 `cookies.txt`，或没放在脚本同级目录 | 改名 / 用 `--cookie 路径` 指定 |
| 写了 cookie 还是未登录 | 粘贴时带了 `Cookie: ` 前缀，或值被换行截断 | 用第三步的转换命令，检查是否一行写完 |
| R-18 搜不到 | 网页端没开「閲覧制限R-18」，或 `--mode` 写成了 `safe` | 网页设置里打开，命令行用 `--mode r18` |
| 一会儿能用一会儿 403 | `cf_clearance` 过期且绑定了旧 IP | 删掉这行，只留 `PHPSESSID` + `device_token` |
| 控制台 `document.cookie` 找不到 PHPSESSID | 它是 HttpOnly 的 | 用应用面板或网络面板取 |

---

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

**批量跑也要 cookie**，用的是同一个 `cookies.txt`。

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

这类作品下载成本也高：一个 100 页作品就是 100+ 张原图，5 个作品实测 738 张。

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
├─ cookies.txt              ← 登录态（自己创建，已被 .gitignore 挡住）
├─ cookies.txt.example      ← 格式样板，只有字段名没有值
├─ tags.txt                 ← 批量清单（已按 TAGS_JP.md 配好模板）
├─ TAGS_JP.md               ← 常用日文 tag 字典，含实测命中数
├─ run_batch.bat            ← 批量执行器（双击即用）
├─ run_batch.ps1            ← 上者的实际逻辑
└─ logs\                    ← 批量日志
```

动图会多出 `<id>_ugoira.zip` 和 `<id>_ugoira_frames.json`，加 `--ffmpeg` 再多个 `.mp4`。

## 故障对照

| 现象 | 原因 | 处理 |
|---|---|---|
| `getaddrinfo failed` | DNS 污染 / 代理没开 | 开系统代理或 TUN，或用 `--proxy` |
| 搜索返回空、`error:true` | cookie 失效 | 重取 `PHPSESSID`，见「绑定 cookie」 |
| 接口 403 / 返回 HTML | Cloudflare 拦 TLS 指纹 | `pip install curl_cffi`；或删掉过期的 `cf_clearance` |
| 下载 403 | 缺 Referer | 脚本已内置，自己改代码时别丢 |
| R-18 搜不到 | 账号没开 R-18 显示 | 设置里开「閲覧制限R-18」，`--mode` 别写 `safe` |
| 只有缩略图 | 用了搜索结果的 `url` 字段 | 脚本已改用 `/ajax/illust/{id}/pages` |
| 429 频繁 | 请求过快 | 调大 `--delay-min/--delay-max` |
| 翻页到不了底 | `p` 约 1000 页封顶 | 用 `--since/--until` 按年/月切片 |
| 中文 tag 搜不到 | tag 以日文为准 | 用日文原名，或 `--tag` 粘 URL |
| 目录名报错 | 作者名含 `/ : *` | 脚本已净化 |

## 安全提示

`cookies.txt` 里的 `PHPSESSID` **等价于你的账号密码**——拿到它的人可以直接以你的身份操作，改密码也无法立即踢掉已持有的会话。

- 别提交到 Git（`.gitignore` 已挡住）
- 别发给别人、别贴进聊天窗口
- 别放进网盘同步目录
- 怀疑泄露就去 <https://www.pixiv.net> 手动退出登录，让所有旧会话失效
