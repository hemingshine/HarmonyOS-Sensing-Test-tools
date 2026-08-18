---
name: Feedback - HdcSocket Protocol
description: hdc server closes TCP after each command; _send_command must reconnect after target and return the active socket
type: feedback
recallCount: 0
---

hdc server (port 8710) closes the TCP connection after **each** command response. After sending `target {sn}` and reading its response, the socket is dead — any subsequent send on the same socket causes WinError 10053 (connection aborted).

**Why:** The hdc protocol design: "hdc server 每条命令后关闭连接，需重新建立." The original `_send_command` sent `target` and then `shell` on the same socket, which fails because the server already closed it. An earlier fix attempt used `_last_sock` to store the replacement socket, but the callers (`shell()`/`shell_raw()`) still read from the original (closed) socket parameter.

**How to apply:** The definitive fix: `_send_command` must **return the actual socket** it uses (which may be a reconnected one after target failure), and callers must use the returned socket for reading. The method: (1) try `target {sn}` + read response, (2) close old socket, (3) reconnect, (4) send shell command on new socket, (5) return new socket. For single-device environments, `target` can be skipped entirely since default device routing suffices. This applies to ALL callers — `shell()`, `shell_raw()`, and any future HdcSocket consumers.
