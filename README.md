# SilkLoom Mobile

批量文本 LLM 处理工具 - Android 移动端版本

基于 Flet 框架，复用桌面版后端核心逻辑。

## 构建 APK

### 方法 1: GitHub Actions (推荐)

推送代码到 main 分支，GitHub Actions 会自动构建 APK。

### 方法 2: 本地构建

1. 安装 Flutter SDK: https://docs.flutter.dev/get-started/install
2. 安装 Python 3.10+
3. 运行: `flet build apk --no-pub`

### 方法 3: Codemagic

使用 codemagic.yaml 配置文件构建。
