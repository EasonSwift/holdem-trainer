# Hold’em Trainer · 德州扑克实战陪练

在 Codex 里坐上六人桌。你只管决定过牌、下注、跟注、加注或弃牌，程序负责发牌、对手行动、边池与结算。每手结束后，陪练会结合你当时能看到的信息复盘一次决策。

**虚拟筹码 · 盲注 1/2 · 每人 200 起步 · Python 3.9+ · 无第三方运行依赖**

## 安装

### 用 GitHub 仓库地址安装

将本仓库的 GitHub 地址粘贴给 Codex，附上这句话即可。

> 请用 $skill-installer 从这个仓库安装 skills/holdem-trainer。

### 下载后本地安装

解压仓库，在包含 `install.py` 的目录运行以下命令。Windows 可将 `python3` 换为 `py -3`。

```sh
python3 install.py
```

默认安装到 `~/.agents/skills/holdem-trainer`。仅复制六个运行文件。目标存在时安装器会停止，更新前请先结束未完牌局，再把原安装目录移到技能目录外备份。只在某个项目使用时，可以在那个项目内运行 `python3 /path/to/install.py --skills-dir .agents/skills`。

安装后在 Codex 中打开一个练习目录。没有识别到 Skill 时重启 Codex，详见 [OpenAI 的 Skill 使用与安装说明](https://developers.openai.com/codex/skills/)。

## 开始第一手

```text
$holdem-trainer 开始实战，轮到我时停下。行动前不提示，结束后复盘。
```

也可以说「我在学底池赔率，到我时先让我自己算，结算后再纠正」或「今天只打三手，然后总结」。暂停时直接说「先不玩了」。下次在同一练习目录输入 `$holdem-trainer 继续上次的牌局`。

| 想做什么 | 对话示例 |
| --- | --- |
| 无人下注时过牌 | 过牌 / check |
| 跟到当前金额 | 跟 / call |
| 下注或加注到指定总额 | 下注 12 / 加到 42 |
| 弃牌或全下 | fold / all-in |
| 查看筹码 | 看账本，列出各家补码和净盈亏 |
| 检查结算 | 用刚才的封牌凭据重放这一手 |

**加到 42** 表示本轮累计投入 42。如果本轮已投 10，就再补 32。仅输入数字时，等于应补金额或跟齐后的总额都表示跟注。建议用「加到」消除歧义。

## 在练什么

五位模拟对手分别采用偏紧、常规、紧凶、松凶和偏爱跟注的打法。他们根据自己的两张牌、公开牌面、下注历史、有效筹码和公开统计评估对手范围。这个模型采用启发式规则和抽样估计，未用真人对局数据校准。每十手会提供一组统计。胜负有随机性，复盘优先看当时的决策与可选行动。

### 封牌与复核

开局时在聊天里保留完整的 SHA-256 摘要。结算后再给出 `proof` 和 `moves`。前者是封牌原文，后者是你的实际行动序列。核验时请使用**开局前的摘要**。程序会先比对摘要，再尝试按动作重放。可请 Codex 完成，也可以在仓库根目录运行以下模板，替换三个引号里的字段，保留引号。

```sh
python3 -B skills/holdem-trainer/scripts/holdem.py verify 'COMMITMENT' 'PROOF' 'MOVES'
```

- `proof` 的 UTF-8 原文不含结尾换行。按竖线划分为协议版本、手数、牌序、行动种子、起始筹码、开局统计、引擎摘要和 Python 版本。摘要不包含未来的玩家动作。请对照聊天中的实际行动检查重放日志。
- 牌序每两字符一张，T 表示 10，s/h/d/c 分别是黑桃、红桃、方块和梅花。第 1–12 张从小盲起发两圈。烧掉第 13、17、19 张，第 14–16、18、20 张是公共牌。
- 摘要能检验封牌后牌序是否改变，无法证明首次发牌没有被筛选。完整重放使用同一版本的程序与 Python。只检查摘要可省略最后一个参数。

## 存档和隐私

在练习目录下保存一份 `.holdem-trainer/session.json`。它含正在进行的手牌，结算时删除该手的牌序、随机种子和动作，只保留总账、手数与统计。不同练习目录拥有独立存档。存档未加密，进行中的牌局请勿查看或共享。聊天里已发出的内容由聊天客户端保留。

- 牌局中断后用同一工作目录续玩。开局和查看状态不会替你执行动作。每次行动都校验回合编号，旧请求不能重复下注。
- 电脑对手清零后下一手补 200。玩家清零后须主动要求补码。净盈亏等于结算筹码减 200 再减累计补码。
- 运行程序本身不联网。Codex 会处理对话和脚本的公开输出。不要提交练习存档。若希望另起一桌，换一个练习目录即可。

## 命令行和测试

也可单独使用脚本，返回 UTF-8 JSON。请在仓库根目录或其他可写的练习目录运行，存档不要放在 Skill 安装目录内。

```sh
python3 -B skills/holdem-trainer/scripts/holdem.py start
python3 -B skills/holdem-trainer/scripts/holdem.py show
python3 -B skills/holdem-trainer/scripts/holdem.py balance
```

使用最新输出中的 `turn` 替换 TURN，根据 `legal` 选择一个动作，如 `act TURN call`、`act TURN raise 12`。先于子命令传入 `--state-dir 目录` 可指定存档位置。`balance` 展示已结算的总账。运行测试不会打开你的练习牌桌。

```sh
python3 -B -m unittest discover -s tests -v
```

## English quick start

Run `python3 install.py` from the extracted repository. In a separate practice workspace, try “Use $holdem-trainer for a six-player play-money game. Speak English, pause for my decisions, and review each hand after showdown.” The CLI emits Chinese logs and structured JSON. Use the same workspace to resume. Only simulated chips are supported.
