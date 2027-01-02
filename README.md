# 阵眼

[English version below](#english)

选一张部落冲突的回放截图，它认出每座建筑、每块城墙在哪一格。认错了可以对着截图改。平板上还能替你把这套阵型摆进游戏的编辑画面，别人做好的阵型文件也能直接导入来摆。识别和摆阵都在本机算，截图和阵型不上传。

**免费，随便用。觉得有用，点右上角的 ☆ Star 鼓励我一下。**

[![实机演示，点开看视频](demo-video.jpg)](https://yidijimao233.github.io/zhenyan/demo.mp4)

*平板实机录屏，66 秒，没有声音。点图播放。*

## 用之前先看

1. **有封号风险。** 游戏对脚本有限制，风险请自我把控。
2. **目前只开放平板端。** 手机上能装、能识别，自动摆阵是关着的，做好了再开放。iPhone 和 iPad 装不了。只认 19 本。
3. **摆到哪一格由你选，只试过战争基地。** 它停在阵型列表等你，点一下要用的那格，再点“就用它”，才会清空那一格、开始摆。别选正在用的。国际服和别的分辨率，要自己先点进那一格，打开编辑画面。国际服只试过 1 套，游戏语言是中文，别的语言没试过。
4. **它不替你保存。** 摆完对着原图看一遍，补上陷阱，再自己点“稍后完成”。两座一样大的建筑放反了，它看不出来。
5. **摆的时候别碰屏幕。** 要停，点上面条子里的“停止”。没摆完就停下的，不管是你停的还是它自己停的，**别保存**，阵型位多半已经清空了。这样退出，原来的阵型还在：
   - 右边的菜单没打开：先点扳手，菜单会打开。
   - 菜单已经开着：别点原来扳手的位置，那里变成了“稍后完成”，点了会保存。
   - 然后点红色的“取消”，弹出“要取消编辑吗？”，再点“确定”。

   国际服的按钮没看过，可能不一样。
6. 特别大的场景（缩到最小以后，地图只占屏幕一小块的那种）和小场景，**只能用“稳定”**。清明、水墨、皮影、青云、大秦以外的皮肤，容易认错。
7. **有的场景还摆不了。** 1 月 2 日试的时候，地面是亮绿色的 Clash-A-Rama 摆不了；冠军舞台的格子里已经有阵型时，它看不清格子大小，会建议先不摆。

这是爱好者做的非官方工具，和 Supercell 没有关系，也没有得到 Supercell 认可。

![左边是原图，右边是认出来的阵型](demo.jpg)

*这张截图模型训练时见过。没见过的图会认错几处，见下面的“做到什么程度”。*

## 下载

到 [Releases](../../releases/latest) 页，在 Assets 里点名字以 `.apk` 结尾的那个。不用注册 GitHub。

现在是 2.0 测试版，用到北京时间 2027 年 1 月 20 日 20:00 为止，到时间自动停用，要换新版。打开应用时会查一次有没有新版，有就提醒，点一下打开下载页；不更新也能接着用，同一个新版只弹一次。

联网只为查新版：应用向 GitHub 问一次最新的版本号，不带截图、阵型、账号和机型。GitHub 和平时打开网页一样，看得到你的网络地址。没有网、连不上 GitHub，识别和摆阵照常，只是收不到提醒，到停用时间前自己来下载页看一眼。

装着 0.4 的，直接装新的，不用先卸载。装过别人改的版本、系统提示装不上，就先卸载那一个。

## 能用在什么平板上

- 安卓 11 以上。
- 屏幕长边是短边的 1.4 到 1.7 倍，比如 2560×1600、2800×1840、2000×1200。4:3 的平板摆不了，识别不受影响。
- 这一版只在一台 2800×1840 的平板上试过。别的分辨率用以前的版本测过，这一版没重测。
- 只支持 64 位系统，近几年的平板都是。

## 怎么用

1. 在游戏里打开回放或侦察画面，缩到最小，让整个村庄都在画面里，截图。
2. 打开应用，点“选择截图”，等十几秒到半分钟。认错、漏认的，点“认错了？对着截图改”，可以补、改、挪、删，也能撤销。
   已经有 JSON 阵型文件的，点“导入阵型文件”，不用截图。只收 19 本。先看预览对不对；文件里的陷阱要自己放，位置画在预览图上。
3. 选一种模式，点“摆上去”。第一次会让你去系统设置里打开“无障碍”，替你拖动建筑要用这个权限。
   安卓 13 以上如果开关是灰的，先到 系统设置 → 应用 → 阵型识别，点右上角三个点，选“允许受限制的设置”，再回来开。
   - **稳定**：摆完自己核对，不对的修好再对一遍。整张地图放得下的约 1 分半到 2 分半，难的场景用过 4 分半。熔岩那类小场景约 2 到 5 分钟，是以前的版本测的，这一版没重测。头一次在某个场景里摆，还要多一分多钟认场景。第一次建议用它。
   - **快速**（测试中）：平时约半分钟，头一次用或建筑升级以后约 1 到 2 分钟。只核对一遍，小场景用不了。
4. 屏幕是 2800×1840、玩国服的，它会自己打开阵型列表，等你选好格子再开始。别的情况，要自己先点进一个没在用的阵型位、打开编辑画面，它再接着摆。

## 做到什么程度

套数还少，当个参考。识别是在电脑上测的，摆阵是在一台 2800×1840 的平板上测的。

**这一版（2027 年 1 月 2 日，国服，只用了“稳定”）**，一共试了 9 套：

- 7 套摆完了，用了 81 到 270 秒。对着原图核过，除了守护者神殿，没有放错的建筑。
- 前 4 套都漏放了守护者神殿，它自己说了。当天修好，后面摆完的 3 套都放上了。
- 2 套没摆成：Clash-A-Rama 认不出地图边界，冠军舞台看不清格子大小。它都停下来说明了，没有说“摆好了”。
- 有一套认偏了 2 块城墙，它没说。
- “快速”和国际服，这一版还没在平板上试。

**以前的版本（2026 年 12 月 27 日）**：

| | 测了多少 | 结果 |
|---|---|---|
| 识别 | 13 张没换皮肤的回放截图 | 平均每张要改 0.31 座建筑、2.23 块城墙；最多的一张改 1 座、6 块 |
| 稳定 | 国服 2 套 | 约 1 分钟和 1 分半摆完。一套 96 座建筑全对；另一套漏认 1 座法术塔，它自己说了，摆上的 95 座全对。两套各摆上 346 块城墙，都是 340 块对，6 块在原图里被挡住，没法确认 |
| 快速（测试中） | 国服 1 套 | 约 1 分半摆完，漏了 1 座防空火箭，它自己说了，点“帮我修好”补上。补完 96 座建筑全对；城墙漏 1 块，11 块被挡住，没法确认 |
| 国际服 | 1 套，游戏语言是中文 | 96 座建筑全对；摆上的 346 块城墙，337 块对，9 块被挡住，没法确认 |

- 识别用的 13 张图不是全新的。被挡住大半的 6 座建筑没算。
- 清明、水墨、皮影、青云、大秦这五套皮肤，只用 8 张平板截图试过，实战回放里还没考。别的皮肤容易认错。
- 稳定两套和国际服那套，都有 4 块城墙没认出来，它自己报了，要自己补；还都有一对迫击炮对调了，它没说。
- 识别认错的，摆上去也是错的。

已知的毛病：

- 碰到没见过的建筑等级，摆对了它也不会说“摆好了”，会列出几样请你看一眼。
- 隐形特斯拉和陷阱在回放里看不见，要自己放。
- 空气炮的朝向、法术塔选的法术、旗上是哪位英雄，它不管，要自己调。
- 格子里长了树的，游戏可能弹窗说有建筑被障碍物挡住。它不认得这个弹窗，要自己点掉。最好先把树清掉。
- 有的场景会多问几次“这里是不是漏了墙”，对着屏幕看一眼再答。
- 改装过的迫击炮和普通的分不出，四面英雄旗也分不出是谁的，可能互相对调。

发现它说“摆好了”、实际却有不对的地方，请开一个 [Issue](../../issues)。截图里别人的名字先涂掉。首页的“导出上次摆阵记录”能导出一份文字记录，里面没有截图，也不会自动发送，可以一起附上。

## 自己打包

要准备 JDK 17、Android SDK 35、Gradle 8.9、Python 3.12。仓库要放在纯英文的路径下。

```bash
python tools/sync_android.py     # 拼出安卓工程，放在 build/app
cd build/app
gradle assembleDebug             # 要先设好 ANDROID_HOME
```

默认的 `python` 不是 3.12 时，用环境变量 `BUILD_PYTHON` 指明。自己打的包和下载页上的签名不同，要先卸载一个才能装另一个。

## 代码和许可

代码和模型按 [AGPL-3.0](LICENSE) 开源。你可以用、改、再发布，但再发布时也要按同样的许可公开源码。训练用的截图和标注没有公开，`coc_vision/detect/` 里的训练脚本要自己准备数据才能跑。用到的数据、工具和库见 [NOTICE.md](NOTICE.md)。

---

# English

**Zhenyan (阵眼)** reads a Clash of Clans replay screenshot and works out which tile every building and wall sits on. If it gets something wrong, you can correct it on the screenshot. On a tablet it can also place that layout for you in the game's layout editor, and you can import a layout file made elsewhere instead of using a screenshot. Reading and placing both run on your device. Your screenshots and layouts are never uploaded.

**It's free to use. If you find it useful, a ☆ Star at the top right would be a nice encouragement.**

The app itself is only in Chinese for now, so buttons are shown below in Chinese with a translation.

[![Demo on a real tablet, click to watch](demo-video.jpg)](https://yidijimao233.github.io/zhenyan/demo.mp4)

*Screen recording on a real tablet, 66 seconds, no sound. Click the picture to play.*

## Read this first

1. **Your account could be banned.** The game restricts scripts. Use it at your own risk.
2. **Tablets only for now.** On a phone you can install it and read layouts, but automatic placement is switched off until it is ready. It does not run on iPhone or iPad. Town Hall 19 only.
3. **You choose the layout slot. Only War Base slots have been tried.** The app stops at the layout list and waits. Tap the slot you want, then tap “就用它” (Use this one). Only then does it clear that slot and start placing. Don't pick a layout you are using. On the international version of the game, or at other screen resolutions, open the slot and enter the editor yourself first. The international version has been tried with one layout only, with the game set to Chinese. No other game language has been tried.
4. **It does not save for you.** When it finishes, check the result against the original screenshot, add your traps, then save it yourself. In the Chinese game the save button is “稍后完成”. If two buildings of the same size are swapped, the app cannot tell.
5. **Don't touch the screen while it is placing.** To stop, tap “停止” (Stop) in the bar at the top. If it stops before finishing, whether you stopped it or it stopped itself, **do not save**: the slot has most likely been cleared already. To leave and keep your old layout:
   - If the menu on the right is closed, tap the wrench to open it.
   - If the menu is already open, don't tap where the wrench was. That spot is now “稍后完成”, which saves.
   - Then tap the red “取消” (Cancel), and tap “确定” (OK) when asked to confirm.

   We haven't checked these buttons on the international version, and they may differ.
6. Very large sceneries (those where the map fills only a small part of the screen when fully zoomed out) and small sceneries **work only in Steady mode**. Buildings with skins are often misread, except for these five sets: Qingming (清明), Ink Wash (水墨), Shadow Puppet (皮影), Qingyun (青云) and Great Qin (大秦). These English set names are our own translations.
7. **Some sceneries don't work yet.** In our tests on 2 January, Clash-A-Rama, which has bright green ground, could not be placed. In the Champions stage scenery (冠军舞台), if the slot already holds a layout, the app can't read the tile size and suggests not placing.

This is an unofficial fan-made tool. It is not affiliated with or endorsed by Supercell.

*The picture near the top of this page shows the original screenshot on the left and the layout the app read on the right. The model saw that screenshot in training. Expect a few mistakes on new ones; see “How well it works” below.*

## Download

Go to [Releases](../../releases/latest) and, under Assets, tap the file ending in `.apk`. You don't need a GitHub account.

This is test version 2.0. It stops working at 20:00 Beijing time (UTC+8) on 20 January 2027, after which you will need a newer version. When you open the app, it checks once for a newer version. If there is one, it tells you, and one tap opens the download page. You can keep using the version you have, and each new version pops up only once.

The app goes online only for this check. It asks GitHub for the latest version number and sends no screenshots, layouts, account details or device model. As with any web page, GitHub can see your IP address. If you are offline or can't reach GitHub, reading and placing still work, but you won't get the reminder, so check the download page yourself before the version stops working.

If you have version 0.4, install this one over it; there is no need to uninstall. If you have a version modified by someone else and the system refuses to install this one, uninstall that one first.

## Supported tablets

- Android 11 or later.
- A screen whose long side is 1.4 to 1.7 times its short side, such as 2560×1600, 2800×1840 or 2000×1200. Placement does not work on 4:3 tablets, though reading a layout still does.
- This version has been tried on a single 2800×1840 tablet. Other resolutions were tested with earlier versions and have not been retested.
- 64-bit systems only, which covers most tablets from recent years.

## How to use it

1. In the game, open a replay or a scouting view, zoom all the way out so the whole village is visible, and take a screenshot.
2. Open the app, tap “选择截图” (Choose screenshot), and wait about 10 to 30 seconds. If something is wrong or missing, tap “认错了？对着截图改” (Correct it on the screenshot) to add, change, move or delete buildings. You can undo.
   If you already have a layout as a JSON file, tap “导入阵型文件” (Import layout file) instead. Town Hall 19 only. Check the preview first. Traps in the file are not placed; the preview shows where they go.
3. Pick a mode and tap “摆上去” (Place it). The first time, you will be sent to system settings to turn on Accessibility, which the app needs in order to drag buildings for you.
   On Android 13 or later, if that switch is greyed out, go to Settings → Apps → 阵型识别 (the app's name), tap the three dots at the top right, choose “Allow restricted settings”, then go back and turn it on.
   - **稳定 (Steady)**: checks its own work, fixes what is wrong, then checks again. Takes about 1.5 to 2.5 minutes when the whole map fits on screen; one difficult scenery took 4.5. Small sceneries such as the lava one take about 2 to 5 minutes; that figure comes from an earlier version and has not been retested. The first time in a new scenery adds a bit over a minute. Start with this mode.
   - **快速 (Fast, in testing)**: usually about half a minute, or 1 to 2 minutes the first time and after you upgrade buildings. It checks only once and does not work in small sceneries.
4. On a 2800×1840 screen with the Chinese version of the game, the app opens the layout list by itself and waits for you to pick a slot. In all other cases, first open a slot you are not using and enter the editor. The app takes over from there.

## How well it works

The number of tests is still small, so treat these as a rough guide. Reading was tested on a computer; placement was tested on one 2800×1840 tablet.

**This version (2 January 2027, Chinese version of the game, Steady mode only)**, 9 layouts tried:

- 7 were finished, in 81 to 270 seconds. Checked against the originals, no building was in the wrong place, apart from the Guardian Shrine (守护者神殿) below.
- The first 4 were missing the Guardian Shrine, and the app said so. We fixed this the same day, and it was placed in the 3 layouts finished after that.
- 2 could not be placed: the app couldn't find the map edges in Clash-A-Rama, or read the tile size in the Champions stage scenery. It stopped and said so both times.
- In one layout, 2 walls were read one tile off and the app did not mention it.
- Fast mode and the international version have not been tried on a tablet with this version.

**Earlier version (27 December 2026)**:

| | Tested on | Result |
|---|---|---|
| Reading a layout | 13 replay screenshots without skins | On average 0.31 buildings and 2.23 walls to correct per screenshot; at worst 1 building and 6 walls |
| Steady | 2 layouts, Chinese version | Finished in about 1 minute and 1.5 minutes. In one, all 96 buildings were correct. In the other, it missed 1 Spell Tower and said so; the 95 buildings it placed were all correct. In each, of 346 walls placed, 340 were correct and 6 could not be checked because they were hidden in the original |
| Fast (in testing) | 1 layout, Chinese version | Finished in about a minute and a half. It missed 1 Air Defense, said so, and added it after “帮我修好” (Fix it for me) was tapped. All 96 buildings were then correct; 1 wall was missing and 11 could not be checked because they were hidden |
| International version | 1 layout, game set to Chinese | All 96 buildings correct. Of 346 walls placed, 337 were correct and 9 could not be checked because they were hidden |

- The 13 screenshots used for reading are not entirely new. Six buildings that were mostly hidden are not counted.
- The five skin sets were tried on only 8 tablet screenshots, not on real battle replays. Other skins are often misread.
- In both Steady tests and the international test, 4 walls were not recognised. The app reported them, and you would need to add them yourself. In all three, one pair of Mortars was also swapped, which the app did not mention.
- If a building or wall is misread, it will be placed wrong too.

Known issues:

- If it meets a building level it hasn't seen, it won't say “摆好了” (All done) even when everything is right. It lists a few things for you to check instead.
- Hidden Teslas and traps can't be seen in replays, so you need to place them yourself.
- It does not set the direction of Air Sweepers, the spell in a Spell Tower, or which hero is on a banner.
- If there are trees in the layout slot, the game may say that some buildings were blocked by obstacles. The app doesn't recognise that message, so dismiss it yourself. It is best to clear the trees first.
- In some sceneries it asks more often than needed whether a wall is missing. Look at the screen before answering.
- It can't tell a geared-up Mortar from a normal one, or the four hero banners apart, so these may be swapped.

If the app says “摆好了” (All done) but something is wrong, please open an [Issue](../../issues). Cover other players' names in your screenshots first. “导出上次摆阵记录” (Export last placement log) on the home screen saves a text log you can attach. It contains no screenshots and is never sent automatically.

## Building it yourself

You need JDK 17, Android SDK 35, Gradle 8.9 and Python 3.12. Keep the repository in a path that contains only English characters.

```bash
python tools/sync_android.py     # assembles the Android project in build/app
cd build/app
gradle assembleDebug             # set ANDROID_HOME first
```

If your default `python` is not 3.12, point the `BUILD_PYTHON` environment variable at one that is. Your own build is signed with a different key from the released one, so uninstall one before installing the other.

## Code and licences

The code and models are released under [AGPL-3.0](LICENSE). You may use, change and redistribute them, but anything you redistribute must also come with its source under the same licence. The screenshots and labels used for training are not public, so the training scripts in `coc_vision/detect/` only run with your own data. The data, tools and libraries used are listed in [NOTICE.md](NOTICE.md) (in Chinese).
