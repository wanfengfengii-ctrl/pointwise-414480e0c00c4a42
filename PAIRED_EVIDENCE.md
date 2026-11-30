# 朗诵会成对席报补证

两份原席报损坏时，值班员可登记两套复原。每套都描述同一段时间里领读席和音响席的动作。各套独立用于原稿续判。

## 登记与查询

`POST /paired_evidence` 收 `round_id`、`bundle_id`、`through` 和 `candidates`。同轮可登记一包，限已停收且未封册的轮次。`through` 等于首次登记时的当前拍，为排他拍界，至少到所有原稿的截止拍。`candidates` 恰有两项，每项含不同的 `candidate_id` 及 `lead`、`sound` 两个动作数组。两席都从轮次开场拍描述到 `through`。例如一包可如下登记。

```json
{
  "round_id": "agree",
  "bundle_id": "P",
  "through": 8,
  "candidates": [
    {"candidate_id": "A",
     "lead": [{"button_id": "L1", "beat": 2, "kind": "pause"}, {"button_id": "L2", "beat": 6, "kind": "resume"}],
     "sound": [{"button_id": "S1", "beat": 4, "kind": "pause"}]},
    {"candidate_id": "B",
     "lead": [{"button_id": "L1", "beat": 4, "kind": "pause"}],
     "sound": [{"button_id": "S1", "beat": 2, "kind": "pause"}, {"button_id": "S2", "beat": 6, "kind": "resume"}]}
  ]
}
```

数组中的 `button_id`、`beat`、`kind` 沿用原席报的按键身份和先后约定，空数组表示该席在前缀内一直运行。相容要求共同拍界内的完整动作及其身份一致。两套均须分别与中心既有确证相容。

首次登记返回 `round_id`、`bundle_id`、`through`、`policy` 及 `candidate_ids`。同轮同号同参重复登记返回首次登记结果，含重开及封册以后。`GET /paired_evidence?round_id=agree` 返回这些字段，其中 `candidate_ids` 为当前可用于判卷的候选号，另有 `awaiting_seats`。单席口径的 `awaiting_seats` 为空，合证口径列尚无足界报告的席。既有确证已达到包界的席算已齐。

## 点收后报

`POST /paired_evidence/report` 收 `round_id`、`seat`、`through`、`actions`，返回与当前查包相同的视图。这是包所在轮次的正式席报入口，作用与原装配接口 `RoundService.deliver_checkpoint` 送入正式席报相同。登记包后，续判使用包和先前点收的正式席报。续判请求本身不构成送报。

后报沿用原席报的共同前缀核对、同报重送和相容旧报不回退的语义。合法后报须与已点收的依据共同得到至少一个当前候选支持。短报可点收并参与相容核验，报告的 `through` 达到或越过包界时才算足界。候选只对包界内的动作作证。

服务选择并公布一种核实口径。`single_seat` 允许一份足界后报生效，缩窄为与已收依据相容的有效套。`both_seats` 要求两席足界报件共同支持候选才缩窄。在等另一席期间，查包与续判仍使用原有效候选。若两份报件无法落入同一套，退回后到的一份，先点收的状态仍可查和续办。

字段或动作格式非法返回 400。未知轮次、查询或送报时该轮无包返回 404。登记时轮次阶段不符、改参或另包、候选与原确证冲突及后报相容性冲突均返回 409。退回保留已有报告和候选。封册后继续查包与复领登记，封册后提交补证后报返回 409。

## 续判和结册

原号用 `/resume_draft` 续判。每套有效候选分别截到该稿原收稿拍，按原计时约定算用时。取这些用时的最小值和最大值，沿用原准时、超时和待核的规则。只要类别一致即可首签。`receipt` 沿用 `minimum_beats` 和 `maximum_beats`，增加 `paired_evidence`，其字段为 `bundle_id` 和签发当时实际使用的 `candidate_ids`。查询、续领和封册均返回同一首执，后报缩窄后亦然。封册仍按首次收稿顺位。普通轮与旧册保持原格式和行为。

示例包登记前，若两席正式报告均延送，第 8 拍的稿件待核。登记上述包后，两套暂停并集均覆盖 6 拍，原稿准时，首执范围为 [2,2]，候选为 A、B。若另一个包用领读、音响均暂停 [0,4) 的 B，8 拍稿的范围是 [2,4]。只支持 A 的音响足界报告先到时，单席口径可为该稿签准时，双席口径仍待核。只支持 B 的领读报告退回，换成支持 A 的领读报告即可结清。这个包的第 5 拍原稿仍可先签 [1,2]。

## 运行

现有 `.pointwise-runtime.json` 保留版本 1。`setup` 列准备命令，`start` 启动本地 API，`readiness_path` 用于确认服务可接请求。`verify` 执行业务断言，`demo` 展示实际办理结果。原 `check_project.py` 与 `examples.replay` 继续用于普通轮。`python3 -B -m examples.paired_fixture baseline` 跑普通停收及席报续办。功能完成后，`python3 -B -m examples.paired_fixture feature` 经 HTTP 核对两套复原、后报和散场册。
