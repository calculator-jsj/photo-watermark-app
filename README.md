# PhotoWatermark

一个简洁高效的批量图片加水印工具，支持 EXIF 拍摄日期自动提取、模板保存、批量导出等功能。适合摄影爱好者、自媒体创作者及企业用户。

---

## ✨ 功能特性
- 批量导入图片或文件夹
- 自动从 EXIF 提取拍摄日期作为默认水印
- 自定义文本水印（字体、大小、颜色、透明度）
- 支持图片水印（Logo）
- 灵活的水印位置（九宫格定位 + 拖拽）
- 实时预览水印效果
- 保存/加载水印模板，快速复用
- 支持命名规则（保留原名 / 添加前缀 / 添加后缀）

---

## 🖥️ 使用方法

### 1. 下载
从 [Releases](https://github.com/你的用户名/photo-watermark/releases) 页面下载适合你系统的版本：
- Windows: `PhotoWatermark_v1.0.zip`


### 2. 安装与运行
- Windows: 解压后双击 `PhotoWatermark_v1.0.exe`

### 3. 基本操作
1. 点击 **导入图片** 或拖拽文件夹到应用窗口
2. 在右侧面板设置水印内容和样式
3. 实时预览水印效果
4. 点击 **批量导出**，选择保存路径即可

---

## 📦 开发与构建

### 环境要求
- Python 3.10+
- 依赖库：`PyQt6`, `Pillow`, `piexif`

### 本地运行
```bash
git clone https://github.com/calculator-jsj/photo-watermark-app.git
cd photo-watermark
pip install -r requirements.txt
python run_gui.py
