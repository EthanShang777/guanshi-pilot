# 具身智能图谱的模型

页面从当期赛道数据读取公司和事件。sector-exploded.png 是用户选定的概念图，原文件直接用于 33 处可点选区域。在 Blender 的 04 集合内也打包了这张图，可打开集合对照第 55 帧。三维网格独立绘制，装配状态在 1 和 110 帧。展开距离按前视图布局，不能用于实际装配。

## 离线重建

使用 Blender 5.3.1。准备一个空输出目录，在里面放置仓库根目录的 sector-exploded.png 和名为 reference.urdf 的 [G1 参考文件](https://github.com/unitreerobotics/unitree_ros/blob/master/robots/g1_description/g1_29dof.urdf)。脚本会检查两份输入的 SHA-256。如果上游文件变化，应检查差异后再更新基准。仅使用关节名称、连接关系和轴向，没有导入原厂网格。

```sh
GUANSHI_OUTPUT=/absolute/path/to/output blender --background --factory-startup --python-exit-code 1 --python tools/build_sector_model.py
```

输出目录中包括观势-具身智能.blend、audit.json、原始网格流 anatomy.bin 和浏览器使用的 gzip 格式 sector-anatomy.bin。可另用下列命令验证保存的文件。

```sh
blender --background --factory-startup /absolute/path/to/output/观势-具身智能.blend --python-exit-code 1 --python tools/check_sector_model.py
```

发布时将压缩后的 sector-anatomy.bin 复制到仓库根目录。网页渲染器从 sector-robot.mjs 构建，见 tools/build-sector-robot.mjs。原图模式不依赖 WebGL。用户主动打开三维时才加载渲染器与网格。

## 核对范围

关节树有 29 个参考节点。左右臂各 7 个、左右腿各 6 个、腰部 3 个。检查参考文件的父子关系与局部轴向标记，没有拟合实机的关节原点、零姿态、行程或动力学。另有 65 组整机显示对象，包含示意五指手。独立关节示例的 7 个功能组放在 02 集合，默认隐藏，避免与整机重叠。两种计数不可互换。

[Shadow Robot 五指手资料](https://www.shadowrobot.com/wp-content/uploads/2024/12/shadow_dexterous_hand_e_technical_specification_20241204.pdf)用于区分五指、掌部、触觉功能。[FHA-C 技术手册第 8 页](https://harmonicdrive.de/fileadmin/Downloads/Produkte/Projektierungsanleitungen/ED_FHA_C_E_1018853_11_2019_V03.pdf#page=8)用于说明一类驱动的功能组成。示例仅表示工作分工。原图中的芯片符号没有实物位置证据，三维图展示散热和线束示意。外观件、紧固件、走线、传感器位置均属示意，未验证尺寸、公差、碰撞、可制造性和实际供应关系。
