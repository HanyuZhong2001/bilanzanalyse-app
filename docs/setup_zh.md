# 开发前设置指南

状态：2026-12-02。本包已经写好规则和记录模板，没有在你的Mac上安装软件、登录GitHub、创建远端仓库或部署App。本轮也没有编写App功能。

## 先纠正几个概念

VS Code是本地编辑器；Claude Code扩展读写当前项目并帮助开发；Git是本地版本控制；GitHub是远端代码仓库；Streamlit是App框架；Streamlit Community Cloud是可选托管服务。GitHub的代码页面、GitHub Pages和Python App运行地址不同。GitHub Pages不能直接运行Streamlit的Python服务。

你可以让Claude主要生成和修改代码，自己负责需求、关键逻辑检查、测试和接受结果。让AI查bug也可以；代码负责人仍须知道输入到输出经过了哪些规则。

## 今天完成私人仓库和规则

1. GitHub个人账户右上角New repository。Owner选你自己，名称例如bilanzanalyse-app，先设Private，可勾选README。不要直接把已有大量项目的仓库当课程试验目录。
2. VS Code按Cmd+Shift+P，运行Git: Clone，粘贴新仓库HTTPS地址。选择Mac上的开发目录，例如个人目录下的Developer。不要把它放进多人同时同步的OneDrive源码目录。选择Open打开本地副本。
3. GitHub的登录授权与Claude的课程账号授权是两次不同登录。VS Code在克隆私人仓库或push时可引导浏览器登录，不需要为普通Git操作另买插件。
4. 将本包内容复制进仓库根目录，保留CLAUDE.md、.gitignore、docs和prompts。README可合并。不要把外层压缩包本身作为源码提交。
5. VS Code终端先查看git --version和python3 --version。Git若触发Mac开发工具安装提示，按系统引导完成。Python若不可用，安装受支持版本；开发和云端选同一版本。
6. 在仓库根目录执行下面两个命令建立并启用虚拟环境。

```bash
python3 -m venv .venv
source .venv/bin/activate
```

7. Cmd+Shift+P，Python: Select Interpreter，选择本项目.venv里的Python。今天不必安装App依赖；下一轮有实现任务时再生成依赖文件并安装。
8. 打开Claude Code扩展，确认当前是课程Team组织。把prompts/setup_review_zh.txt原文发给它。本轮只检查环境和需求，不写app.py、不调用付费模型。
9. 在扩展输入框底部选择Auto。若组织限制导致没有该选项，按可用模式设置并核对管理员限制；不要把Cowork的模式与扩展的模式当作同一个全局开关。
10. Source Control查看变更，暂存准备文件，输入提交说明，例如chore: add project rules and prompt log，再Commit并Push/Sync。若Git尚未设置提交姓名邮箱，按VS Code提示设置你实际使用的身份。
11. 在GitHub网页核实准备文件已经出现在预期的Private仓库。Settings中的Collaborators可邀请两位队友；这是源码访问，与App测试访问分开。

## 下一轮有App后再发布

1. 先完成真正可运行的app.py、依赖文件和本地启动检查。标准启动形式是python -m streamlit run app.py；当前包没有app.py，所以现在还不能运行此命令获得应用。
2. 确认真实PDF经过提取和人工确认得到结果；记录已知限制。
3. 登录Streamlit Community Cloud并连接个人GitHub，为指定仓库授权。Create app选择仓库、分支和app.py。
4. Advanced settings选择匹配的Python版本。把API key填在服务端Secrets，不发到聊天、不提交Git。
5. 部署成功后获得https://某个名称.streamlit.app地址。把这个App地址给队友，而不是GitHub代码页或localhost。
6. 私有App需要邀请查看者并登录，但不需要队友安装开发环境。当前Community Cloud文档说明一次仅允许一个private app。公开App需另外决定开放范围和API用量控制。
7. 本地和云端分别配置Secrets；你的本地secret文件不会自动被GitHub上传到云端。无API权限时，不要假装Live抽取已经可用。

## 权限和数据

- Auto能减少常规确认，但不会替你创建GitHub/Streamlit连接，也不会绕过组织管理员的禁止规则。
- 只需项目目录、当前私人仓库和托管服务。浏览、编辑代码及本地测试不要求连接私人Gmail、全盘文件或所有仓库。
- CLAUDE.md是模型上下文，不是强制安全配置。重要权限在实际权限面板、连接授权和运行环境中设置。
- 项目资料可被Claude云端处理；“保存在本地”不等于“不上传给模型”。公开年报、私人Excel、个人邮件和API密钥应区别处理。
- Private GitHub控制代码访问；托管服务有自己的仓库权限、日志和访问者设置。检查API key不在代码、导出、浏览器输出和日志里。
- .gitignore只影响尚未跟踪的文件，不能移除已经提交到历史中的秘密。已泄露密钥要撤销并换新，不能仅删文件。
- 切换到Auto也不能保证不会误操作。保留Git历史，按任务授权推送和部署；未经指示不改公开范围、计费或删除原始数据。

## Word和用户指南

先在共享Project中附上实际存在的任务文件和当前决定，再使用prompts/word_draft_de.txt。它会要求创建结构和已知内容，把未完成开发和验证留作真实占位。

小组提纲没有明确字体、行距、页边距、引用格式的完整参数。任务另指向Moodle更上方的formale Vorgaben，需补取那份文件。A4、11至12号字等只能暂作编辑选择，不能称为老师要求。

14页Arbeit本身就是包含开发与验证的Anwendungsleitfaden。第5章承担主要操作指南，第2、3章解释专业基础与流程，第6、7章说明可信度、错误和限制。没有发现额外强制单独用户手册的要求；可选一页Quickstart作为附录或App内帮助。
