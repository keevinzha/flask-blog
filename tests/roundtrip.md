---
title: 信息熵与 KL 散度
custom_note: "保留我" # 未知字段
---

# 信息熵与 KL 散度

当 $p_i=q_i$ 时，散度为零。[^note]

$$
\begin{aligned}
D_{\mathrm{KL}}(P\|Q)
&= \sum_{i=1}^{n} p_i \log \frac{p_i}{q_i} \\
&= 0 \quad (P=Q).
\end{aligned}
$$

| 事件 | P | Q |
| --- | ---: | ---: |
| A | 0.5 | 0.5 |
| B | 0.5 | 0.5 |

![采样曲线](https://images.example.com/blog/curve%20A.png?v=2&size=large)

- [x] 核对公式
- [ ] 在手机上补一段直觉解释

```python
price = "$10"
example = "![仅为代码](https://images.example.com/code.png)"
```

[^note]: 此处假设所有概率均为正。
