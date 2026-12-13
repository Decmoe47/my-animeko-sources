# 2026-12-13 订阅回归记录

本次用 Windows、Python HTTP 客户端、Beautiful Soup、Chrome DevTools、Java 21、ffprobe 和 ffmpeg 验证。没有运行 Animeko 或 iOS 真机。所有“正常”“已修复”均限定在表中写明的环节，没有任何一项据此认定为客户端实播通过。

## 逐源结果

A 指《葬送的芙莉莲》，B 指《孤独摇滚！》。表中两组数字按 A、B 顺序列出。常规番剧只读公开搜索结果、详情、播放页及其内嵌元数据。媒体请求仅使用 Blender Foundation 的 [Sintel（CC BY 3.0）](https://durian.blender.org/about/)，站内又名《辛特尔》《寻龙记》。测试抽取了多线路的前几条及首尾集，未遍历每一集。

下表字段均相对于 replace.arguments.searchConfig。剧集选择器在 selectorChannelFormatFlattened 内，视频规则在 matchVideo 内。没有删除源或固化媒体地址。

| 源 | 修复前现象及原因 | 修改字段 | 结果与边界 |
|---|---|---|---|
| 稀饭动漫 Next | JSON API 搜索及详情原本可用，偶发超时 | 无 | 复测 2×28、1×12 集。未找到可授权的播放样本，未请求签发接口 |
| 2k动漫 | 原配置仅选网页专线，另一路标为 APP 专线 | 无 | 网页线 28、13 项，播放页 200。内嵌值不是直接 HTTP 地址，未判定 APP 线路可用 |
| 嘀嗒影视 | 部分番可用，A 以短名和全名搜索均无结果 | 无 | B 有 4 组，仅匹配超清标签的线路进入抽测，页面可读，媒体未确认 |
| 七色番 | 搜索和列表原本正常 | 无 | A 两组各 28，B 两组 12、13 项。播放页有播放器数据，未见可直接判定的明文媒体地址 |
| 叽哔动漫 | 原本能匹配两个样本各 3 条线路的 HLS 候选 | 无 | 各 28、12 集。开放电影实测见下 |
| 森之屋动漫 | 搜索和列表原本正常 | 无 | 各 1 条线路，28、12 集。页面可读，静态提取未确认媒体 |
| 动漫共和国 | 曾超时及 502，短词“葬送”还会命中同名电影 | 无 | 恢复后全名 3×28、2×12，抽取的 5 个 HLS 候选均命中。开放电影暂无片源，服务稳定性未确认 |
| 海星动漫 | 部分线路空列表 | 无 | 前 6 组各 28、12 集，另 1 组为空。iframe 静态地址为空，开放电影无集可选 |
| 嘀哩嘀哩 | “暂无资源”占位项没有 href，原选择器仍会收录 | selectEpisodesFromList、selectEpisodeLinksFromList | 已修复并验证。名称与链接同步过滤，A 从 29 项变为 28 个有效链接，B 有 12 个，iframe 需动态加载 |
| 番茄动漫 | v3、v6、v8.tlkqc.com 未列入规则，部分带查询参数的清单也会漏匹配 | matchVideoUrl、matchNestedUrl | 已修复匹配。A、B 各 3 个候选均命中，保留 .top 包装页提取，拒绝测试分片和 HTML。实测见下 |
| 追剧影院 | vip.lz-cdn 数字域名上的带参直链会先命中嵌套页规则 | matchNestedUrl | 带参模拟回归通过。A 抽到的 3 个站外网页均跳过，B 的 1 条 HLS 命中，另一条无扩展名未确认 |
| 风车动漫(里番) | 原本能从 iframe 提取清单 | 无 | A、B 各 1 条线路。开放电影可解码，存在时间戳与速度波动，见下 |
| 黑猫动漫 | 额外把 {page} 换成 1 曾返回 404，官方网页搜索只替换 {keyword} | 无 | 保留原模板复测 6×28、6×12。播放页 200，动态 iframe 和媒体未确认 |
| wedm | vip.dytt-hot.com 带参媒体被当嵌套页，旧规则仅特殊处理另两域 | matchNestedUrl、matchVideoUrl | 已修复带参模拟样本，分片跳过。A、B 分别 3、4 组，抽取各 3 条真实候选均命中。未请求媒体 |
| MiFun | “展开全部”是 javascript:void(0)，混入每组末尾 | selectEpisodesFromList | 已修复并验证。每组 29→28、13→12，沿用快看和特快筛选，分别抽测 2、1 条有效线路。静态数据未确认媒体 |
| DM84 | Kazumi 1.5 联合 XPath 阻断构建，旧订阅仍用旧域名。带参清单会被当嵌套页 | 转换器及 matchNestedUrl | 已恢复上游同步，新域名 dm84.top，两组各 28、单组 12 集。带参清单模拟通过，实际 hhplayer iframe 参数不是明文媒体地址，未确认后续嗅探 |

## 媒体证据及兼容性

- 风车。隔离 Chrome 的网络记录中出现 bfbf123.xyz 的播放器 iframe，未观察到浏览器实际播放。Java 按最终规则从该请求提取 bfikuncdn.com 清单。按配置的 iPhone UA、空 Referer 和固定 Sec 请求头读取主清单及子清单，共 444 个分片，27 处不连续标记。抽检第 1、223、444 片，HTTP 200，ffprobe 识别 H.264 和 AAC，前两片 1280×720，末片 1920×1080。FFmpeg 从 0、400、750 秒分别独立起播约 18 秒，速度 2.38、0.78、1.24 倍。另从 370 秒连续解码 70 秒，1707 帧，平均 1.58 倍。空输出复用器报告 DTS 非单调，不能仅凭该警告判定客户端卡顿原因。未验证全片、同一播放器来回拖动或每段内容是否有插播。
- 叽哔、番茄。两站的 play.xluuss.com、hn.bfvvs.com 均返回 160 片的 AES-128 清单。番茄两路第 1、81、160 片均返回 HTTP 200 和 video/mp2t。以上 4 路用 FFmpeg 原生 HLS 启用 TLS 校验，分别从 0 和 410 秒起播，各解码 14 秒，8 次均正常退出且无错误输出，速度 1.91 至 3.06 倍。两站 v8.tlkqc.com 在本机遇到 TLS EOF，curl 的 Schannel 握手也失败。匹配到 URL 不能修复传输失败。未关闭证书校验，未替换域名。

## 规则依据与复现

- [网页搜索与视频匹配](https://github.com/open-ani/animeko/blob/240f7aeb38bfa08f9169212837f10fe464dc1149/app/shared/app-data/src/commonMain/kotlin/domain/mediasource/web/SelectorMediaSourceEngine.kt#L298-L340) 先检查嵌套规则，再用 find 查找视频，优先取命名组 v，否则使用完整请求 URL。视频 UA 优先使用非空 searchConfig.userAgent，再取 addHeadersToVideo.userAgent。Referer 来自 addHeadersToVideo.referer。[线路选择](https://github.com/open-ani/animeko/blob/240f7aeb38bfa08f9169212837f10fe464dc1149/app/shared/app-data/src/commonMain/kotlin/domain/mediasource/web/format/SelectorChannelFormat.kt#L153-L194) 按索引配对标签和列表，独立的剧集名称和链接也须按索引对齐。
- [Apple 解析器](https://github.com/open-ani/animeko/blob/240f7aeb38bfa08f9169212837f10fe464dc1149/app/shared/app-data/src/appleMain/kotlin/domain/media/resolver/MediaResolver.apple.kt#L195-L246) 使用 WKWebView 导航和脚本钩子。HTML 中的候选地址、Chrome 请求和客户端能观察到的请求并不等价。[HLS 预处理](https://github.com/open-ani/animeko/blob/240f7aeb38bfa08f9169212837f10fe464dc1149/app/shared/app-data/src/commonMain/kotlin/domain/media/hls/PlatformHlsPlaybackPreparer.kt#L485-L531) 启用后还涉及请求头、分片与 Range。FFmpeg 独立起播不能验证 AVKit 缓冲、代理或拖动行为。
- 运行 python scripts/build.py 获取实时上游，再用 python -m unittest discover -s scripts/tests 测试。Java 用例需 JDK 17 或更高版本，未安装 Java 时会跳过。用例使用保留域名或示例路径，不发起媒体请求。线上结果属于本次抽样，不保证上游后续状态。公开页面用 Python CSS 选择器近似验证，没有执行完整客户端的标题、集数匹配与缓存逻辑。
