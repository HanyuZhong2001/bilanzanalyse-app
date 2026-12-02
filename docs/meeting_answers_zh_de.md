# 会议问题与中德对照拟答

依据：Emma 的 Brainstorming，状态 2026-12-01。以下是供下一次会议讨论的建议，不冒充已经形成的团队决定。Hanna 的代码职责已由本人明确。原文标注 Treffen am 02.12.；会议日期以你们实际约定为准。

|编号|问题中文|中文拟答|德语拟答|状态和依据|
|---|---|---|---|---|---|
|T1|选择A、B还是C？|建议C作为主线，A作有时限的备选试验，B用来讨论和写作。C符合Hanna负责代码和长期保留仓库的目标；仍需小组确认。|Wir schlagen C als Hauptlinie vor. A bleibt eine kurz zu prüfende Alternative, B dient Facharbeit und Texten. Die Gruppenentscheidung steht noch aus.|建议；S1、S3、S9|
|T2|谁负责App、验证、章节和视频？|Hanna负责代码与技术整合。建议其余两人分担专业规则、独立验证、使用说明和视频，具体人选在会上决定；每项安排第二人复核。|Hanna übernimmt Code und technische Integration. Fachregeln, unabhängige Validierung, Anleitung und Video verteilen wir im Treffen; jede Aufgabe erhält eine zweite prüfende Person.|Hanna角色已明确；其余待定|
|T3|怎样收集Prompt-Protokoll？|共同CSV作索引，每条重要提示词单独保存原文、上下文版本、关键回答、代码版本和验证结果；会话定期导出。App内的抽取提示词另行版本化。|Wir führen einen gemeinsamen CSV-Index, speichern zentrale Originalprompts mit Antworten und Versionsbezug und exportieren Sitzungen. Extraktionsprompts der App werden separat versioniert.|建议；S3、S24|
|T4|何时放入Henkel和Beiersdorf的Excel？|放入共享文件夹，同时标明年份、IFRS/合并口径及检查状态。Henkel目前是待复核参考，不应预设为正确答案。|Wir legen die Dateien mit Berichtsjahr, Abschlussart und Prüfstatus ab. Henkel bleibt bis zur fachlichen Freigabe eine vorläufige Referenz.|参考状态须标明|
|T5|要问Knut是否开通Cowork和Project共享吗？|Project已在使用，先由三人实际检查访问，不重复假定未开通。Cowork只有准备使用且受限时才问。C更应优先问API额度、负责人和截止日期。|Den vorhandenen Projektzugriff prüfen wir direkt. Cowork fragen wir nur bei Bedarf nach. Für C klären wir vorrangig API-Zugang, Budget und das Ende der Freischaltung.|账户实际状态未代查；S16、S28|
|K1|是否采用AI读取、人确认、代码计算？|采用。增加标准/报表范围识别、程序证据检查、用户确认调整规则、计算后的合理性检查和待人工审核的解释。|Ja. Wir ergänzen die Erkennung der Abschlussart, Belegprüfungen, bestätigte Bereinigungsentscheidungen und nachvollziehbare Ergebnisprüfungen.|建议；S14|
|K2|V1包含哪些功能？|真实PDF上传与抽取、字段及来源复核、固定核心指标、数据具备时的ROI分解和简单结果页。先验证少量指标，但最终范围须对照课程目录。|V1 umfasst echten PDF-Import, belegte Rohwerte, Bestätigung und feste Kernkennzahlen. Den ROI-Baum rechnen wir nur mit freigegebenen Definitionen und verfügbaren Daten.|建议；课程规则待确认|
|K3|IFRS、HGB与定性分析如何界定？|优先IFRS合并报表；识别到HGB或单体则提示不支持，不做未经验证的简化分析。定性、ESG和综合判断至少在目标流程中有人工引导位置，最终简化范围要透明说明。|Wir begrenzen den Kern auf IFRS-Konzernabschlüsse. HGB wird erkannt und abgegrenzt. Qualitative Analyse, ESG und Gesamturteil werden im Zielprozess mit menschlicher Prüfung berücksichtigt.|建议；S17、S18|
|K4|采用完整Baetge/Kirsch/Thiele目录还是Excel选择？|以当前课程要求为准，先整理模板18项时间比较及其中9项行业比较，统一公式后决定最终目录。Excel是案例实现，不自动决定整个App的通用规则。|Maßgeblich sind die aktuellen Vorlesungsvorgaben. Wir erfassen zunächst die 18 beziehungsweise 9 Kennzahlen der Vorlage und geben ihre Definitionen gemeinsam frei.|课程模板；不是已获减量许可|
|K5|只用当前年报中的上一年数据够吗？|两年期末值和期间流量可先做基础同比；若比较两年的平均余额指标，往往还需上一年前的期初值。Restatement后的上年数可与旧年报不同。|Für einfache Vorjahresvergleiche oft ja. Für durchschnittsbasierte Vorjahreskennzahlen brauchen wir gegebenenfalls ein weiteres Eröffnungsdatum; Restatements sind gesondert zu prüfen.|依公式和数据而定|
|K6|行业由用户选还是App推荐？|App建议并说明理由，用户确认。Henkel、Beiersdorf是多业务集团，不强行唯一映射；可以提示某项比较不可直接解释。|Die App schlägt eine Branche mit Begründung vor, die Nutzerin bestätigt. Bei Mischkonzernen zeigen wir Einschränkungen der Vergleichbarkeit ausdrücklich.|建议；S17、S18、S19|
|X1|Artifact能否调用Claude读取PDF？|官方确认Artifact可调用Claude，不用开发者API key；但本项目的App内PDF上传、逐页证据和长报告处理仍须用真实文件实测。|Integrierte Claude-Aufrufe sind bestätigt. Den PDF-Upload innerhalb des Artifacts, belastbare Belege und lange Berichte müssen wir praktisch testen.|平台能力已确认，项目可行性待测；S1、S2|
|X2|整个250多页PDF还是相关页？|用户可上传完整报告，程序先定位合并报表和相关附注，再分批处理并保留原始页码。不能未经验证承诺一次完整读完；Henkel官方2024文件有396页。|Die Nutzerin lädt den Bericht hoch; wir lokalisieren relevante Konzernseiten und verarbeiten sie bei Bedarf in Blöcken mit Originalseitenzuordnung.|设计建议；S13、S17|
|X3|怎样可靠记录页码和引文？|优先原生Citations，代码保留PDF物理页、印刷页标签和文档ID；仍要核对金额所在年份/列/单位。严格JSON输出与原生Citations不能同一请求开启。|Wir nutzen möglichst native Citations und erhalten Dokument-ID sowie PDF- und Druckseiten. Jahr, Spalte und Einheit werden zusätzlich geprüft; striktes JSON ist damit im selben Request inkompatibel.|S14、S15|
|X4|C的API由谁付、App在哪运行？|优先问Knut是否领取并分配课程组织共享API额度；不能把自己的Team席位当作自动可用API。部署建议Streamlit Community Cloud，密钥放服务端Secrets，先本地后云端。|Zuerst klären wir das vom Owner verwaltete API-Guthaben. Die Anwendung läuft zunächst lokal und danach beispielsweise in Streamlit Community Cloud; Schlüssel bleiben serverseitig.|待管理员确认；S9、S12、S16|
|F1|Bundesbank统计是否是HGB单体数据？|核对的Verhältniszahlen方法使用法律上独立企业的单体数据，结构以HGB为参照，不是IFRS集团均值。应限定为所选统计系列，且核对具体年份及定义，避免声称所有Bundesbank数据都一样。|Die geprüfte Reihe beruht auf Einzelabschlüssen rechtlich selbstständiger Unternehmen und einer HGB-orientierten Struktur. Ein IFRS-Konzernvergleich ist deshalb methodisch eingeschränkt.|S19：PDF第1页和第6页；实际采用版次待定|
|F2|Henkel、Beiersdorf使用Umsatzkostenverfahren吗？|是。Henkel由2024合并GuV的按功能列示结构判断；Beiersdorf在会计政策中明确说明。人员费用可能见附注，但不能保证另有单独材料费用，销售成本也不等于材料费用。|Ja. Henkel zeigt eine funktionsbezogene GuV; Beiersdorf nennt das UKV ausdrücklich. Materialaufwand darf nicht mit Umsatzkosten gleichgesetzt werden; gesonderte Angaben sind je Bericht zu prüfen.|S17：印刷页211、322、334；S18|
|D1|App必须公开，还是截图、视频、链接足够？|现有要求明确要真实可测试的应用和演示，没有明确要求互联网公开。建议先给课程/小组可用的链接并保留本地启动方式；截图和视频不能代替实际功能。公开范围问老师。|Gefordert ist eine vorführbare, testbare Anwendung. Eine allgemeine Veröffentlichung ist nicht ausdrücklich genannt. Wir schlagen Kurszugang plus lokale Startmöglichkeit vor und klären die Zugriffsform.|需老师确认公开范围|
|D2|Prompt附录有页数上限吗？|提纲写无页数限制但可能另设上限，目前不能确定。内部保留完整记录，论文附录精选关键迭代，问老师是否另有限制。|Die Gliederung nennt zunächst keine feste Grenze und lässt eine Obergrenze offen. Wir behalten intern die vollständigen Nachweise und klären den abzugebenden Umfang.|未知；须向老师核对|
|D3|是否有学校AI使用声明模板？|附件没有给出模板，不能猜。先询问模板；同时记录工具、用途、生成内容处理方式和人工检查，以便之后如实填写。|Eine Vorlage liegt uns nicht vor. Wir fragen danach und dokumentieren bereits Werkzeuge, Einsatzbereiche und menschliche Prüfungen für eine spätere korrekte Erklärung.|未知；须向老师核对|

## 建议在Brainstorming里修正的内容

- 把“是否会编程待确定”和“Emma负责App”改为“Hanna负责代码和技术整合”；其余职责待团队分配。
- 将“有手工Excel”与“Excel已经核对正确”分开。
- 将“degressive Abschreibung仅HGB”删除：IAS 16.62也允许反映经济利益消耗模式的递减折旧。
- 不把生产成本范围、开发成本资本化等复杂差异概括为“IFRS没有这类事项”。HGB 248的选择权和IFRS开发支出满足条件后的资本化要求是不同规则。
- 不要求上年报告和当前报告上年列绝对相等。合规的重述、并购价款分摊等也会导致差异。
- Cowork项目“永远只在本机”已经不是当前通用描述；官方现有云端项目，但本地文件夹仍留在本机。代码共享使用Git，经典Project上下文仍需明确导入本地代码上下文。
- CLAUDE.md可以随仓库共享；本机Auto Memory不能当作全组共识。
- Word在线共同编辑与源码文件同步是不同问题；代码以Git正式版本为准。
- 正文14页与3分钟MP4、30分钟PPT的交付要求保留。附录视频链接不替代MP4。
- 验证提前到权限有效期内，避免把关键验证留到12月28日。

## Henkel 2024查阅位置

以下针对已核对的官方2024德文PDF，PDF物理页按阅读器从1开始；不应把偏移套用到别的文件。

|用途|印刷页|PDF物理页|查阅内容|
|---|---|---|---|
|判断UKV|211|213|合并GuV按销售成本、销售和管理等功能费用列示。这里依据报表结构作判断，不伪造公司直接声明。|
|确认IFRS合并口径|220|222|合并报表编制基础说明。出现HGB 315e引用并不改变其IFRS口径。|
|区分销售成本与材料费用|322|324|附注25说明销售成本包含直接成本和生产间接费用等。|
|人员费用范围|334|336|附注35的人员费用表和脚注，表列值排除了与人员有关的重组费用。|

请在实际使用的本地PDF中再次核对页码；不同导出版本可能改变物理页，金额和脚注的语义不变。

## 依据链接

- [S1 Artifacts und integrierte KI](https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them)
- [S2 Artifacts teilen](https://support.claude.com/en/articles/9547008-share-artifacts)
- [S3 Claude Code in VS Code](https://code.claude.com/docs/en/vs-code)
- [S9 Streamlit bereitstellen](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
- [S12 Streamlit Secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)
- [S13 API PDF Anforderungen](https://platform.claude.com/docs/en/build-with-claude/pdf-support)
- [S14 API Quellenbelege und Kompatibilität](https://platform.claude.com/docs/en/build-with-claude/citations)
- [S15 API Structured Outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
- [S16 Team API Guthaben](https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans)
- [S17 Henkel Geschäftsbericht 2024](https://www.henkel.com/resource/blob/2043308/44441de22bcd27879af8d79d7cde562b/data/2024-geschaeftsbericht.pdf)
- [S18 Beiersdorf Grundlagen 2024](https://reports.beiersdorf.com/geschaeftsbericht/2024/konzernabschluss/konzernanhang/grundlagen-und-methoden.html)
- [S19 Bundesbank Methodik Verhältniszahlen Mai 2026](https://www.bundesbank.de/resource/blob/804236/c92f4eed3b81b3323c699007c32384fe/472B63F073F071307366337C94F8C870/2-methodische-erlaeuterungen-data.pdf)
- [S20 IAS 16 Abschreibungsmethoden Absatz 62](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX%3A32015R2231)
- [S22 HGB 248](https://www.gesetze-im-internet.de/hgb/__248.html)
- [S23 HGB 274](https://www.gesetze-im-internet.de/hgb/__274.html)
- [S24 Claude Prompting Best Practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)
- [S27 Cowork Projects](https://support.claude.com/en/articles/14116274-organize-your-tasks-with-projects-in-claude-cowork)
- [S28 Classic Projects erstellen und teilen](https://support.claude.com/en/articles/9519177-how-can-i-create-and-manage-projects)
