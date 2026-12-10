---
name: FitMVP 评测标注台
description: 每道题是一张检品吊牌，判定就是盖章。
colors:
  stock: "#DCE3DA"
  stock-deep: "#CDD6CB"
  tag: "#FBFBF8"
  ink: "#1E2A33"
  ink-hover: "#2C3D49"
  ink-2: "#44535C"
  faint: "#68736B"
  stroke: "#AEB9AC"
  empty: "#9AA69C"
  rule: "#C3CCC1"
  rule-tag: "#E3E7E1"
  ok: "#2B4C7E"
  ok-wash: "#E4EAF3"
  no: "#C8402A"
typography:
  display:
    fontFamily: "-apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, sans-serif"
    fontSize: "30px"
    fontWeight: 700
    lineHeight: 1.3
  headline:
    fontFamily: "-apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, sans-serif"
    fontSize: "20px"
    fontWeight: 700
    lineHeight: 1.6
  title:
    fontFamily: "-apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.6
  body:
    fontFamily: "-apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "-apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.6
  caption:
    fontFamily: "-apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.6
  code:
    fontFamily: "ui-monospace, SF Mono, Menlo, monospace"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: 1.4
  num-id:
    fontFamily: "Barlow Condensed, PingFang SC, sans-serif"
    fontSize: "16px"
    fontWeight: 500
    letterSpacing: "0.02em"
    fontFeature: "tnum"
  num-stat:
    fontFamily: "Barlow Condensed, PingFang SC, sans-serif"
    fontSize: "17px"
    fontWeight: 600
    letterSpacing: "0.02em"
    fontFeature: "tnum"
  seal-glyph:
    fontFamily: "-apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, sans-serif"
    fontSize: "17px"
    fontWeight: 700
    lineHeight: 1
rounded:
  xs: "3px"
  sm: "4px"
  md: "6px"
  tag: "10px"
  pill: "14px"
  seal: "50%"
spacing:
  xs: "6px"
  sm: "10px"
  md: "16px"
  lg: "24px"
  xl: "40px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tag}"
    rounded: "{rounded.md}"
    padding: "7px 14px"
  button-primary-hover:
    backgroundColor: "{colors.ink-hover}"
    textColor: "{colors.tag}"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "6px 13px"
  button-ghost-hover:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tag}"
  chip:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "3px 12px"
  chip-pressed:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tag}"
  view-tab-selected:
    backgroundColor: "{colors.tag}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "6px 12px"
  rail-row:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "8px 10px"
  rail-row-current:
    backgroundColor: "{colors.tag}"
    textColor: "{colors.ink}"
  tag-card:
    backgroundColor: "{colors.tag}"
    textColor: "{colors.ink}"
    rounded: "{rounded.tag}"
    padding: "26px 40px 30px"
  seal-empty:
    backgroundColor: "transparent"
    textColor: "{colors.faint}"
    typography: "{typography.seal-glyph}"
    rounded: "{rounded.seal}"
    size: "46px"
  seal-ok-on:
    backgroundColor: "transparent"
    textColor: "{colors.ok}"
    typography: "{typography.seal-glyph}"
    rounded: "{rounded.seal}"
    size: "46px"
  seal-no-on:
    backgroundColor: "transparent"
    textColor: "{colors.no}"
    typography: "{typography.seal-glyph}"
    rounded: "{rounded.seal}"
    size: "46px"
  seal-void:
    textColor: "{colors.ink}"
    rounded: "{rounded.seal}"
    size: "30px"
  field:
    backgroundColor: "#FFFFFF"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "8px 10px"
---

# Design System: FitMVP 评测标注台

## Overview

**Creative North Star: "检品吊牌"**

每道题是一张挂在衣服上的检品吊牌：淡灰绿检品卡纸做底，当前题是一张吊牌白的卡片，左上角打一个孔眼；判定不是开关，是两枚圆章，「合」盖藍印、「否」盖朱肉。吊牌下半截是判定撕页，用一道打孔虚线和题面隔开。拒绝的是类目默认：中性灰侧栏 + 表格 + 蓝色开关的通用标注工具。

密度按「一次连续判几十条」来定：键盘优先（T/F 盖章、1–4 切维度、/ 写理由），当前题展开、其余题在左栏压暗。层级只靠字号和字重，不靠套框；颜色只为判定服务。

**Key Characteristics:**
- 卡纸底 + 吊牌白卡片 + 孔眼，物件感来自真实吊牌而不是装饰。
- 只有两种表意墨色：藍印（合）与朱肉（否）。
- 未判是虚线空圈，已判是双圈实章，改判留下作废的旧印。
- 编号与计数用窄体 Barlow Condensed，中文一律系统黑体。
- 期望与模型输出以一条中线左右对照。

## Colors

冷灰绿纸面上两枚印泥色，其余全部是墨色深浅。

### Primary
- **藍印** (#2B4C7E)：「合」章、已确认状态章、保存成功、脚本通过、字段一致标记、焦点环。
- **朱肉** (#C8402A)：「否」章、字段不一致的差异词、脚本失败、保存/校验错误。

### Neutral
- **检品卡纸** (#DCE3DA)：页面底色；也是孔眼和 `code` 底色。
- **卡纸深** (#CDD6CB)：卡纸上的悬停底（视图切换、左栏行）。
- **吊牌白** (#FBFBF8)：当前题吊牌、门页、汇总表、选中的视图标签、选中的左栏行。
- **墨蓝黑** (#1E2A33)：正文、主按钮底、选中筛选签底；中线用它的 22% 透明度。
- **墨蓝黑·悬停** (#2C3D49)：主按钮悬停。
- **次墨** (#44535C)：次要字、标签、元信息；卡纸与吊牌上都 ≥4.5:1。
- **淡墨** (#68736B)：未盖章的章字、输入占位；吊牌上 ≥4.5:1。
- **描线灰** (#AEB9AC)：筛选签边框、未盖章的虚线圈、键位 `kbd` 边框。
- **空位灰** (#9AA69C)：只作描边（未判小圆点、未确认小章），不承载文字。
- **卡纸分隔** (#C3CCC1)：卡纸上的分隔线、撕页打孔线。
- **吊牌分隔** (#E3E7E1)：吊牌内的行线、编号框、输入框边。
- **藍印淡** (#E4EAF3)：文字选区底。

### Named Rules
**The Two Inks Rule.** 表意只用藍印和朱肉两种墨色，不加第三种状态色（无黄色待定、无绿色成功）。未判用虚线和淡墨表示，不用颜色。

**The Stroke-Only Grey Rule.** #9AA69C 只能描边；任何需要读的字（章字、占位）至少用 #68736B。

**The Token-Level Diff Rule.** 意图字段不一致时只给不同的词上朱肉，不把整格染红。

## Typography

**Body Font:** 系统黑体（-apple-system → PingFang SC → Hiragino Sans GB → Microsoft YaHei）
**Number Font:** Barlow Condensed 500 / 600（自托管，OFL，拉丁子集）

**Character:** 中文用系统黑体保持编辑效率；编号和计数换成窄体数字，像吊牌上的货号，等宽数字（tnum）便于竖向对齐。

### Hierarchy
- **Display**（700，30px，1.3）：吊牌上的题目，`text-wrap: balance`；门页标题同族 26px。
- **Headline**（700，20px）：汇总页与空状态的段标题。
- **Title**（600，15px）：判定行的维度名。
- **Body**（400，14px，1.6）：题面与模型输出，最长 68ch。
- **Label**（400，13px）：元信息、组头、字段名、按钮外的控件文字，色用次墨。
- **Caption**（400，12–12.5px）：对照栏栏名、表头、状态栏。
- **Num-id**（Barlow 500，16px，0.02em，tnum）：题号（RC01、G01）。
- **Num-stat**（Barlow 600，17px）：汇总表计数。

### Named Rules
**The Size-Only Hierarchy Rule.** 层级只靠字号与字重拉开，不靠给标题套框、加底色块或加色条。

**The Narrow Numbers Rule.** Barlow Condensed 只用于编号与计数，不用于中文、不用于标题或正文。

## Layout

桌面三段：顶栏 56px（产品名、视图切换、轮次、筛选、导出）；工作区为左栏 320px + 主区；底部依次是可选提示条与状态栏（保存状态 + 键位提示）。页面本身不滚动，左栏与主区各自滚动。

主区内边距 28px 40px，吊牌最大宽 1080px，内边距 26px 40px 30px；题目与元信息向右让出 26px 给孔眼。期望 / 模型输出两栏 `1fr 1px 1fr`，栏距 28px；意图逐字段对照为 `96px 1fr 28px 1fr`，中间一列是带竖中线的一致/不一致标记。判定行 `180px 1fr auto`，最小高 64px，右端两枚章。

断点：≤1100px 左栏收到 240px、隐藏产品名、吊牌内边距 22px 24px；≤760px 单列，左栏限高 34vh，中线对照改上下，理由输入换到第二行，隐藏键位提示。

## Elevation & Depth

纸张叠放：卡纸是桌面，吊牌是放在上面的一张纸，阴影柔和、只向下，不用硬偏移阴影。选中状态（视图标签、左栏当前行）用更轻的同类阴影把它「提」到纸面上。孔眼用内阴影表示打穿。

### Shadow Vocabulary
- **吊牌** (`0 6px 18px rgba(30,42,51,.14)`)：当前题吊牌。
- **门页吊牌** (`0 8px 24px rgba(30,42,51,.14)`)：打开文件夹的门页。
- **纸面表格** (`0 6px 18px rgba(30,42,51,.1)`)：汇总表、空状态。
- **选中行** (`0 2px 6px rgba(30,42,51,.12)`)：左栏当前题。
- **选中标签** (`0 1px 3px rgba(30,42,51,.12)`)：顶栏选中视图。
- **孔眼** (`inset 0 1px 2px rgba(0,0,0,.28)`)：吊牌左上角 14px 圆孔。

### Named Rules
**The Current-Tag-Lifts Rule.** 只有当前对象被提起（吊牌白 + 阴影）；其余左栏行压暗到 opacity .78（这是对比度下限，不再更暗）。

## Shapes

小圆角的纸：吊牌 10px，按钮 / 行 / 输入框 6px，编号框与图 4px，`code` / `kbd` 3px，筛选签 14px 胶囊。所有判定物件都是正圆：章 46px，作废旧印 30px，状态章 40px，左栏小章 22px，判定小点 9px，孔眼 14px。章盖下去随机倾斜（`--r`，默认 -7deg），每题每维度角度固定。撕页用 2px 圆点虚线分隔，理由输入用 1px 短划虚线下划。

## Components

### Buttons
- **Shape:** 6px 圆角，`inline-flex`，图标 16px 线性 SVG 在前。
- **Primary:** 墨蓝黑底、吊牌白字，7px 14px，字重 500；悬停 #2C3D49。
- **Ghost:** 1px 墨蓝黑描边、透明底，6px 13px；悬停反相为墨底白字。小号 3px 10px、13px。
- **Disabled:** opacity .4。
- **Focus:** 全局 2px 藍印外描边，偏移 2px。

### Chips / Filters
- **Style:** 1px #AEB9AC 描边、透明底、14px 胶囊、13px 字；下拉筛选同形。
- **Pressed:** 墨蓝黑底、吊牌白字。

### View Tabs
- 次墨字、6px 圆角；悬停卡纸深底；选中为吊牌白底 + 墨字 600 + 选中标签阴影（像抽出的一张小牌）。

### Rail Rows
- 孔眼小圈（10px，2px #8B978E 描边）+ 题号（Num-id，42px 宽）+ 题面单行省略 + 右端状态。
- 默认 opacity .78；悬停 1 + 卡纸深底；当前行吊牌白底 + 选中行阴影。
- 运行视图右端是逐维度 9px 小点（未判虚线空圈、合藍、否朱）；金标准视图右端是 22px 小章（已确认藍字「确」，待确认空圈）。
- 组头写题数与未判定数，数字加粗墨色。

### Tag Card（签名组件）
- 吊牌白、10px 圆角、吊牌阴影、左上 20px/20px 处 14px 孔眼。
- 自上而下：元信息行（13px 次墨，编号用 Num-id 墨色）→ 题目 Display → 中线对照 → 脚本判定行 → 打孔虚线 → 判定撕页 → 备注。

### Seal（签名组件）
- **未盖：** 46px 圆，1.5px #AEB9AC 虚线，章字淡墨 17px/700；悬停描边与字变次墨。
- **已盖：** 双圈——外圈 3px 实线 + 内收 2px 吊牌白间隙 + 1px 发丝内圈，章底一圈 8% 墨色晕；按章色（藍 / 朱）着色并倾斜。
- **盖章动作：** 0.26s 从 1.28 倍、35% 透明压到原位，缓动 `cubic-bezier(.16,1,.3,1)`；减少动态时取消。
- **作废旧印：** 本次会话改判前的章缩成 30px，原墨色 38% 透明、2px 描边，一道 2px 墨色斜线（-24deg）划过；排在新章左侧。

### Intent Field Diff
- 四列网格，行线吊牌分隔色；中列竖中线 + 14px 圆标记：一致为藍印空心圈，不一致为朱肉实心点；不一致的值里只有差异词标朱肉 600。

### Inputs / Fields
- **判定理由：** 无框，透明底，13px 次墨；悬停 / 聚焦出现 1px 虚线下划，字变墨色。占位淡墨。
- **备注 / 金标准编辑：** 1px 吊牌分隔色描边、6px 圆角、白底，内容自适应高（`field-sizing: content`）；聚焦描边变藍印；校验失败描边朱肉，下方 12.5px 朱肉错误文字。

### Status Bar & Banner
- 状态栏 12.5px 次墨，已保存藍印、出错朱肉，右侧键位 `kbd`（Barlow 11.5px，#AEB9AC 描边）。提示条吊牌白底，内含命令 `code` 与小号 ghost 按钮。

## Do's and Don'ts

### Do:
- **Do** 把判定做成章：未判虚线空圈，已判双圈实章并倾斜，改判保留作废旧印。
- **Do** 只用藍印 #2B4C7E 表示「合 / 通过 / 已保存 / 已确认」，朱肉 #C8402A 表示「否 / 不一致 / 错误」。
- **Do** 让当前题吊牌白 + 阴影，其余左栏行保持 opacity .78。
- **Do** 题号与计数用 Barlow Condensed（tnum），中文用系统黑体。
- **Do** 用 2px 圆点虚线把判定撕页和题面分开。
- **Do** 意图对照只标差异词。

### Don't:
- **Don't** 加第三种表意色（黄色待定、绿色通过、紫色强调都不要）。
- **Don't** 用开关、复选框或打分控件代替印章；判定只有二元。
- **Don't** 给标题套框或加色块来表示层级。
- **Don't** 让可读文字落在 #9AA69C 上；它只描边。
- **Don't** 把左栏非当前行压得比 .78 更暗。
- **Don't** 把 Barlow Condensed 用在中文或正文上。
- **Don't** 用硬偏移阴影；纸张阴影只向下、柔和。
