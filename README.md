# 均线排列提醒

每 15 分钟检查一次永续合约的 15 分钟 K 线：

**当 MA5/MA10/MA20/MA30 由「混合」转为「单边排列」时，发一封邮件。**

- 不做任何方向判断
- 不计算止损止盈
- 不加任何过滤条件

## 邮件格式

| 项目 | 内容 |
|---|---|
| 主题 | `邮件` |
| 正文 | `B出现信号` / `E出现信号` / `B出现信号，E出现信号` |

B 和 E 分别代表两个监控品种，具体标识不在仓库中写明。

## 部署

### 1. 配置 Secret

仓库 → Settings → Secrets and variables → Actions → New repository secret

| 名称 | 是否必填 | 内容 |
|---|---|---|
| `MAIL_USER` | 必填 | 发件邮箱 |
| `MAIL_PASS` | 必填 | SMTP 授权码（不是登录密码） |
| `MAIL_TO` | 选填 | 收件邮箱，不填则发给发件邮箱 |
| `INST_B` | 选填 | 覆盖 B 的合约标识 |
| `INST_E` | 选填 | 覆盖 E 的合约标识 |

> QQ 邮箱授权码：网页版 QQ 邮箱 → 设置 → 账户 → 开启「POP3/SMTP服务」→ 按提示发短信 → 得到 16 位授权码。

### 2. 打开写权限

仓库 → Settings → Actions → General → Workflow permissions

选择 **Read and write permissions** 并保存。

不开启的话，最后回写 `state.json` 会失败。

### 3. 手动测试

仓库 → Actions → 「B/E 信号提醒」→ Run workflow

日志示例：

```
B：最近 3 根无新排列
E：最近 3 根无新排列
```

未配置邮件参数时会跳过发信，只打印。

## 本地测试

```powershell
$env:HTTPS_PROXY="http://127.0.0.1:7897"
$env:HTTP_PROXY="http://127.0.0.1:7897"
python scan_signal.py
```

## 注意事项

- **定时任务有延迟**：GitHub 的 cron 高负载时可能延迟几分钟。
- **60 天规则**：仓库 60 天无活动，Actions 会自动停用。脚本每天更新一次 `state.json` 保持活跃。
- **只提醒，不下单**：不连接交易账户。
- **同一排列只发一次**：`state.json` 记录每个品种上次通知的时间戳。

## 文件说明

| 文件 | 作用 |
|---|---|
| `scan_signal.py` | 扫描 + 发邮件 |
| `state.json` | 记录上次通知时间 |
| `.github/workflows/signal.yml` | 每 15 分钟定时任务 |
| `requirements.txt` | Python 依赖 |
