# 集成05原样快照（2026-12-08）

本分支以kzthecreator/GuideBot-UniTree的main为基点，加入机器人/home/lxy/GuideBot_full_flow_doubao_05实际文件；原始源码内容不改写，不替换绝对路径，不改启动方式。没有修改机器人，也没有合并main。

## 文件布局

- 仓库根目录：05大仓库原文件。原main中不在05导出范围内的文件仍保留；这不是将整个上游历史删除重建。
- machine_snapshot/GuideBot-UniTree_navigation_test_20261202：05实际引用的外部导航目录所需脚本、启动器、建图、采点、地图、路线、配置及导航工具。保留原相对目录结构和符号链接，不与05内部同名脚本混合覆盖。
- 根目录assets/audio/tour：固定讲解源音频，不是现场麦克风录音。
- machine_snapshot/home_lxy/.local/share/guidebot/tours/bundles/3985f917fcfb18f5f172f8294d12d6bf483facadabbd97ce9fecc82d621f896f：当前三站11段音频、manifest和动作编排资源，原样保存。
- machine_snapshot/home_lxy/.local/share/guidebot/deps-doubao-02-settle/motion/build-guidebot-layout/motion_library_server：当前机器实际使用的原生动作程序。程序依赖架构与动态库，不代表其他机器可直接执行。
- EXTERNAL_INSTALLS.txt：未嵌入Git源码的外置安装文件清单、Python包列表及Docker镜像标识。
- FILE_SHA256.json：对已收录源文件和依赖快照的校验记录。

## 当前入口与依赖

入口为/home/lxy/GuideBot_full_flow_doubao_05/start_full_tour.sh，配置runner=tour_integrated_05.py。导航实际根目录仍为/home/lxy/GuideBot-UniTree_navigation_test_20261202/runtime/navigation/g1_nav2，默认路线仍为enter_test_05.json。本分支不擅自将这些路径改为相对路径。

建图入口是共享导航目录对应项目下test/tools/navigation/mapping.sh；采点工具为test/tools/navigation/route_points.py，包含2026-12-07增加的--use-goal-as-audience选项。共享目录的实际版本与05目录的副本可能不同，两个版本分别保留。

## 外部环境边界

这是一份源码、地图、固定资源和已列出的运行资产快照，不是整机镜像。Conda环境、Foxy系统安装、Humble Docker镜像、Unitree SDK及CycloneDDS安装、外置语音/唤醒/对齐模型和音频库、ROS编译安装空间没有打包进Git。它们的位置/版本在EXTERNAL_INSTALLS.txt及项目既有setup文档中记录；不将“列入清单”等同于“文件已上传”。离线完整恢复还需要另行保存这些外部安装资产并核对许可与分发方式。

排除凭证、现场录音、运行日志、socket、进程锁和Python缓存。凭证仍须操作者自行配置，绝不提交conversation.env。

## 校验与上传状态

准备提交前对导出的05源码、共享导航和固定资源逐文件校验，确保收录的原文件没有改写。新分支不会自动改变机器人或main。

当前认证账号ilovemeat1026-ux对目标仓库API返回push=false。只有取得目标仓库写权限后，才可把这个本地分支推送到指定仓库；本地提交不等于远端上传成功。不擅自改为fork冒充目标仓库。
