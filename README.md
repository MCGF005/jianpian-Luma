<p align="center">
  <img src="docs/images/luma.svg" width="960" alt="映存 Luma · Jianpian for Windows">
</p>

<p align="center">
  <strong>映存 Luma</strong> 是基于 <a href="https://www.jianpian.tv/">荐片网站（www.jianpian.tv）</a> 制作的第三方 Windows 视频下载工具。<br>
  输入片名或粘贴播放页链接，选好剧集和目录，就能边下边看。每集单独保存为 MP4。
</p>

<p align="center">
  <a href="https://github.com/MCGF005/jianpian-Luma/releases/download/v1.0/Luma-1.0-Windows-x64.zip"><img src="docs/images/download.svg" width="346" alt="立即下载映存 1.0 Windows x64 压缩包"></a>
</p>

<p align="center">
  <strong>v1.0</strong> &nbsp;·&nbsp; Windows 10 / 11 x64 &nbsp;·&nbsp; 57.4 MiB &nbsp;·&nbsp; 解压即用<br>
  <a href="https://github.com/MCGF005/jianpian-Luma/releases/tag/v1.0">版本说明</a> &nbsp;·&nbsp;
  <a href="https://github.com/MCGF005/jianpian-Luma/releases/download/v1.0/SHA256SUMS.txt">SHA-256 校验值</a> &nbsp;·&nbsp;
  <a href="docs/guide.md">详细手册</a> &nbsp;·&nbsp;
  <a href="https://github.com/MCGF005/jianpian-Luma/issues">反馈问题</a>
</p>

## 主要功能

| 功能 | 使用方式 |
| --- | --- |
| 搜索与解析 | 按片名搜索，用海报、年份和地区区分同名作品。也支持荐片播放页和公开的 HTTPS M3U8 点播地址。 |
| 批量选集 | 勾选想看的几集，或一键全选。队列支持同时下载 1 到 6 部影片。 |
| 自动选线 | 逐集试读，优先选择可用的最高分辨率。同分辨率优先选试读更快的线路，也可以手动锁定。 |
| 动态线程与续传 | 根据下载速度和超时情况调整线程。重新打开软件后会校验已有分片，继续未完成的任务。 |
| 预览与保存 | 首个分片就绪后可在浏览器中预览。MP4 保存成功后自动清理对应的临时分片。 |

## 使用教程

**首次使用** 先[下载 Windows 压缩包](https://github.com/MCGF005/jianpian-Luma/releases/download/v1.0/Luma-1.0-Windows-x64.zip)，完整解压，双击 `Luma-1.0.exe`。无需另装 Python、FFmpeg 或荐片客户端。程序未签名，建议先核对上方的 SHA-256 校验值。

### 01　搜索片名，选对版本

输入片名，按 **Enter** 或点击 **搜索 / 解析**。点击海报进入详情。选错时点击 **返回搜索结果**，也可以按 **Alt + 左方向键**。如果已经复制了荐片播放页链接，可以直接粘贴到同一个输入框。

![映存搜索页，按分类、海报、年份和地区查找影片](docs/images/search.png)

### 02　勾选剧集，选择保存位置

剧集可以多选或全选。单集影片等线路比较完成后即可添加。默认沿用自动选线，如需指定线路，双击试读通过的那一行。点击 **选择目录**，再点 **加入下载队列**。

![映存选集页，展示全选、线路对比、保存位置和加入下载队列](docs/images/episodes.png)

### 03　查看进度，边下边播

在 **下载队列** 右上角调整同时下载部数。点选正在下载的任务，等开头分片就绪后点击 **边下边播**。进度到 100% 后还需要合并，等任务移到 **已完成**，双击即可播放 MP4。

![映存下载队列，展示多任务进度、剩余时间和边下边播按钮](docs/images/queue.png)

*以上为映存 1.0 的软件界面截图。搜索页展示公开搜索结果，选集和队列页使用示例数据，线路、速度和进度仅供演示。*

## 常见问题

**点了窗口右上角的 ×，下载还会继续吗？**

会。窗口隐藏到系统托盘后，双击托盘图标可恢复。要保存进度并完全退出，右键托盘图标选择 **退出映存**，或按 **Ctrl + Q**。

**网页能播放，软件却没有可用线路怎么办？**

网页和软件的检测方式不同。先点 **重新检测** 查看试读结果。已有任务可以暂停后查看 **备用线路**。换到不同片源需要重新下载，原来的分片会保留。仅限客户端的资源、直播和 DRM 受保护内容不受支持。

**下载中断后，可以删除 `.LumaParts` 吗？**

这个文件夹保存了续传和重新合并所需的分片。请保留它，等成片保存成功后由软件清理。

---

映存由第三方独立开发，与荐片网站无官方隶属关系。搜索词会发送至荐片，播放清单和分片会从相应媒体站点获取。只使用可信链接，并确保有权保存相关内容。域名在检查和连接时可能解析到不同地址，存在访问本机或内网的风险。

[完整使用说明与构建方法](docs/guide.md) · [第三方许可与源码](THIRD-PARTY.txt) · [下载源码包](https://github.com/MCGF005/jianpian-Luma/releases/download/v1.0/Luma-1.0-source.zip)
