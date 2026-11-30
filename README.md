# 榆桥朗诵会计时与交班服务

榆桥社区文化站的周末朗诵会上，领读席登记讲解暂停，音响席登记设备暂停。值班员收稿时取得原收稿拍，主持人凭正式首执与冻结的散场册交班。

## 启动与核验

在项目根目录使用 Python 3.11，无第三方依赖。

```sh
python3 -B -m rounds.http serve --data-dir ./run --port 8765
python3 -B check_project.py
python3 -B -m examples.replay
```

服务监听 `127.0.0.1`，启动后输出含实际端口的 JSON。`--port 0` 由系统分配端口。`serve` 可反复使用同一运行目录，已有记录保留。控制台物化时提供 `check_project.py`，它运行 `tests` 的完整回归。也可直接使用 `python3 -B -m unittest discover -s tests -t . -v`。

`python3 -B -m examples.replay` 在独立临时目录按固定拍序运行真实 HTTP 演练并对照预期。`python3 -B -m examples.replay --seed ./run` 显式登记样例轮次配置，可同参重跑。同轮已有不同配置时报告冲突并保留用户记录。服务启动时保留原样，不导入样例。

## 值班操作

POST 使用 `Content-Type: application/json` 与表中所列字段，GET 使用查询参数。返回体为 JSON。标识须为非空可打印文本。两席的标识为 `lead` 和 `sound`。

| 方法与路径 | 输入 | 正常结果 |
| --- | --- | --- |
| `POST /open_round` | `round_id`, `opening_beat`, `limit` | 原配置、当前拍及 `accepting`。同参重复读取当前轮况。 |
| `POST /press_button` | `round_id`, `seat`, `button_id`, `beat`, `kind` | 原动作与按键号。`kind` 为 `pause` 或 `resume`。 |
| `GET /seat_status` | `round_id`, `seat` | 本地 `state`、已受理 `actions`、已结束拍的 `confirmed` 以及中心的 `delivered_through` 和 `latest_notice`。 |
| `POST /submit_draft` | `round_id`, `submission_id`, `manuscript_id` | 原收稿拍及 `pending`、`on_time` 或 `late`。正式状态含 `receipt`。 |
| `POST /resume_draft` | 与交稿相同 | 续办原单或复领已发首执。 |
| `GET /judgment_status` | `submission_id` | 读取当前判定和既有首执。 |
| `POST /seal_round` | `round_id` | 停止新收稿，有未结稿件时返回 `pending_ids`，结清后返回冻结册。 |
| `GET /read_book` | `book_id` | 读取原册与严格按首次收稿顺位排列的条目。 |

例如发送 `POST /open_round`，请求体为 `{"round_id":"R","opening_beat":0,"limit":3}`。拍源是持久的演练拍。另一个终端可执行 `python3 -B -m rounds.http advance --data-dir ./run R 2`，随后在第 2 拍用 `POST /press_button` 发送 `{"round_id":"R","seat":"lead","button_id":"L1","beat":2,"kind":"pause"}`。新动作必须发生在当前拍。同拍两席可分别改变状态。同拍重复请求按原号复领，同席另号变化则拒绝。轮次停收后仍可推进拍序和处理席端动作，以支持原件结清。

不存在的轮次、席、交稿号或册号返回 404。非法配置、字段和拍号返回 400。轮次配置冲突、按键号异参、非法状态变化、停收后新稿与交稿号异参返回 409。错误体的 `error` 为稳定错误码。交稿号全局绑定轮次和稿件，按键号在同轮同席内唯一。

## 计时与交班

拍号为非负整数。新一轮两席均运行，按键从登记拍开始生效。原收稿拍为截止且排除该拍，暂停并集内每拍只扣一次。限额可用 JSON 数字或十进制字符串精确传递，返回配置中的 `limit` 是十进制字符串。等于限额为准时。

每席先提交本地实按。其报告包含排他查实拍界和该界前的完整动作。正常本机输送在待办件核验时取得截至原收稿拍的两席报告。演练可独立推迟某席报告，保留本地动作受理。中心持久接收相容前缀，同报可重放，旧报不回退。现场查询保留本地实按，判卷从中心收到的报告取证。孤立通知供现场核对，查实拍界由完整报告确认。

在原收稿窗口内，窗口长减已证暂停并集是有效用时上界，两席已证运行交集是下界。上界不超过限额立即签准时，下界超过限额立即签超时，其余待核。`receipt` 保存首次签发时的 `minimum_beats` 和 `maximum_beats`。相等时就是精确用时，已签范围在补报后原样复领。待核回复只含原交稿身份、原拍和状态。封册先停收，未清时返回完整待核清单且未分配册号。正式册包含 `book_id`、`round_id` 和 `entries`，每个条目保存原稿件、原收稿拍及首执。

样例中领读席暂停 `[2,6)`，音响席暂停 `[4,8)`。第 8 拍收稿此前只有领读报告，限额 3 时先待核。第 12 拍音响报告到达后，原单以第 8 拍为截止，用时为 2 拍，签准时。随后封册、重开、原号读册和同参复领。样例输入与手算预期分别保存在 `examples/day.json` 和 `examples/day-expected.json`。
