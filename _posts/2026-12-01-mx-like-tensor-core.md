---
layout: post
title: "MX-like Tensor Core for LLM Inference with NPU Integration via Hardware-Software Co-Design Exploration"
date: 2026-12-01 09:55:00 +0800
permalink: /2026/12/01/mx-like-tensor-core/
categories: [论文笔记]
tags: [Quantization, MX, FP4, NPU, Tensor Core, DSE, Hardware-Software Co-Design]
reading_status: read
paper:
  title: "MX-like Tensor Core for LLM Inference with NPU Integration via Hardware-Software Co-Design Exploration"
  authors: "Zijun Zhao, Ruichu Ao, Stef Cuyckens, Marian Verhelst, Chao Fang"
  venue: "ASP-DAC"
  year: 2027
  url: "https://arxiv.org/abs/2610.26083"
  code: "https://github.com/KULeuven-MICAS/MX-Like-for-LLM-Inference"
---

> KU Leuven, ESAT-MICAS. 本文阅读基于 arXiv:2610.26083v1（2026 年 10 月 19 日）。论文首页标注 ASP-DAC 2027（2027 年 1 月 25–28 日），此处采用论文所列会议年份，并非表示会议已召开。

## 1. 研究问题：共享尺度到底应该怎样编码

这篇论文值得关注的是 Scale 的格式，而不只是 FP4、FP6 或 FP8 的选择。相同的元素位宽下，Scale 可以让两个量化配置具有很不同的精度和硬件成本。

OCP MX 使用只有指数的 UE8M0，尺度相乘可以转化为指数调整；NVFP4 使用带尾数的 UE4M3，并额外引入 FP32 的 Per-Tensor Scale（PTS）。两者各选了一个固定的尺度格式。作者把中间的指数/尾数分配也纳入搜索，同时放开 Activation 与 Weight 的精度限制。

![MX-like 三维设计空间与自动化软硬件联合探索框架](/assets/images/mx-like/original/fig-1.png)

*原文 Fig. 1（PDF 第 1 页）：MX-like 三维设计空间与自动化软硬件联合探索框架。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*

真正要回答的问题是：把共享尺度做得更精细，是否值得多增加一部分乘法器和累加器面积？如果答案依赖 A/W 的格式，就不能把三个维度分别优化。本文因此为每个配置生成专用 MAC，再把模型量化精度和实际综合成本放在一起比较。

## 2. 块量化与两种现有标准

### 2.1 共享尺度的计算过程

块量化把一组数值的动态范围交给共享尺度 S，块内各元素只保留低位宽的 q。设第 b 个块包含 B 个元素：

$$
\hat{x}_{b,i}=S_b q_{b,i},\qquad i=1,\ldots,B
$$

论文使用向上舍入的尺度选择方法，先由块中绝对值最大值和元素格式的最大可表示值确定理想尺度：

$$
S_b^*=\frac{\max_i|x_{b,i}|}{Q_{\max}},\qquad
S_b=\operatorname{RoundUp}_{\mathrm{scale}}(S_b^*)
$$

选定 S 后，将 x/S 量化为目标元素格式，重建时再乘回 S。本文取 block size=16，是为了与 NVFP4 的实验设置一致。**这里的 block 不是 GEMM mapping 中的 tile。** 一个 tile 可以包含多个共享尺度的数据块。

对于每元素 4 bit、每 16 元素共享一个 8 bit scale 的配置，仅考虑数据编码本身，平均存储位宽为：

$$
b_{\mathrm{eff}}=4+\frac{8}{16}=4.5\ \mathrm{bit/element}
$$

所以 FP4 并不意味着存储和传输开销恰好是每元素 4 bit。这里的 4.5 bit 是只计元素与共享尺度的理论值，不包含 PTS、对齐、填充和系统控制开销。

### 2.2 MX、NVFP4 与 MX-like 的区别

| 格式 | 块尺度 | 特点 |
|---|---|---|
| OCP MX | UE8M0 | 尺度为 2 的整数次幂，指数范围大，但尺度粒度较粗 |
| NVFP4 | UE4M3 + FP32 PTS | 块尺度可取非整数次幂，额外使用张量级尺度 |
| NVFP4-like（NV） | UE4M3，不含 PTS | 本文用于隔离块尺度格式影响的对照 |
| MX-like | UE8M0 至 UE0M8 的无符号尺度家族 | 将全部 8 bit 分配给指数及尾数，并允许非对称 W/A 精度 |

本文使用的 UE8M0、UE4M3 等符号表示共享尺度的数据格式，而不是被量化的 FP4/FP6/FP8 元素格式。NVFP4 的 UE4M3 保留了用于与 FP8 对齐的未使用符号位；本文考察将该位用于指数或尾数后的 UE5M3、UE4M4 等格式。

Table 1 中最值得区分的是设计时生成和运行时切换。已有可扩展精度硬件会复用计算资源，另一类方法则复制不同精度的计算单元。它们都不容易分离单个格式本身的实现成本。本文的做法是固定微架构，为每个格式配置单独生成 RTL。也就是说，这不是在一块 Tensor Core 上运行时任意切换全部格式，而是比较不同专用实现。

## 3. Scale、Activation 和 Weight 的联合搜索

### 3.1 指数与尾数如何分配

Activation 和 Weight 可选择六种 OCP MX 元素格式：FP4 E2M1、FP6 E2M3/E3M2、FP8 E4M3/E5M2、MXINT8。FP 格式包含符号位，E 和 M 分别指指数位和尾数位。共享尺度则采用无符号 UEeMm 格式，其中 e+m=8，另加入 UE4M3 作为对照。对于同一设计点，Activation 和 Weight 可以使用不同的元素格式，但共享尺度类型相同，实际尺度数值仍可因块而异。

论文 Eq. (1) 给出了带尾数尺度的解码方式。设指数编码为 e_b，尾数编码为 m_b，bias 为指数偏置：

$$
\mathrm{bias}=2^{e-1}-1
$$

$$
S=\begin{cases}
2^{e_b-\mathrm{bias}}(1+m_b/2^m),& e_b>0\\
2^{1-\mathrm{bias}}m_b/2^m,& e_b=0
\end{cases}
$$

UE8M0 单独按照 OCP MX 规则解码：有限尺度为 2^(e_b−127)，编码 255 保留给 NaN。UE0M8 是没有指数位的搜索端点，不宜把正常指数分支机械套用到该端点。

在同一指数区间，以该区间下界为单位，m=0、3、4 的尾数步长分别为 1、1/8、1/16。分配给尾数的位越多，尺度可以选得越细，但留给指数的位也越少。这正是 UE5M3 与 UE4M4 需要实际比较的原因。

### 3.2 量化算例：共享尺度为何重要

用一个小算例看两种 Scale 的区别（非原文实验）。设 16 元素的块中最大绝对值为 9，另有一个元素 4.5。FP4 E2M1 最大有限值为 6，理想尺度为 9/6=1.5。

UE8M0 仅能取 2 的整数次幂，向上舍入后得到 S=2。4.5/2=2.25，若采用最近值舍入，则量化到 FP4 的 2，重建为 4。对于能够精确表示 1.5 的分数尺度，4.5/1.5=3，量化及重建后仍为 4.5。

| 项目 | UE8M0 | 可表示 1.5 的分数尺度 |
|---|---:|---:|
| 理想尺度 | 1.5 | 1.5 |
| 实际尺度 | 2 | 1.5 |
| 原元素 | 4.5 | 4.5 |
| FP4 量化元素 | 2 | 3 |
| 重建值 | 4 | 4.5 |

这个例子里，两种配置的元素格式完全相同，重建误差却不同。差异只来自 Scale 的舍入。不过更细的尺度不能消除块内异常值，也不保证所有元素的误差都更小。

### 3.3 对称与非对称精度

作者允许 A/W 使用不同格式，依据是 Activation 往往有更明显的异常值和长尾，而 Weight 更接近高斯分布。于是可以先保持 Weight 为 FP4，再尝试提高 Activation 的精度。后文推荐的 A6W4 就是 E2M3 激活配 E2M1 权重，而不是两者统一使用 FP6。

### 3.4 为什么先排除指数不足的尺度

![不同共享尺度下对称及非对称格式的相对 PPL 退化](/assets/images/mx-like/original/fig-2.png)

*原文 Fig. 2（PDF 第 3 页）：不同共享尺度下对称及非对称格式的相对 PPL 退化。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*

Fig. 2（第 3 页）使用 Qwen2.5-3B 和 Llama-3.2-1B，在 WikiText-2 上抽取 30 条长度 2048 token 的序列进行初步搜索。作者使用相对困惑度退化（Relative PPL degradation），即论文 Eq. (2)：

$$
\Delta\mathrm{PPL}\%=\frac{\mathrm{PPL}-\mathrm{PPL}_{\mathrm{base}}}{\mathrm{PPL}_{\mathrm{base}}}\times100\%
$$

PPL_base 为相应模型的全精度基线；ΔPPL 越低表示量化后语言建模能力保持得越好。Fig. 2 中 OVF 表示 ΔPPL 超过 40% 的配置，不是对每一个此类配置都单独证明发生了数值溢出。

Fig. 2(a) 比较对称格式，指数位少于 4 的尺度在大多数配置中表现较差，因为动态范围不足。Fig. 2(b) 固定 FP4 Weight，改变 Activation 精度和 Scale，分数尺度与非对称精度均可明显改善 FP4 场景。该图同时显示，在所测设置中引入 FP32 PTS 带来的额外精度收益有限，而按作者的实现分析需要两次额外全张量遍历。由此，作者将后续候选尺度缩小至 UE8M0、UE7M1、UE6M2、UE5M3、UE4M4 与 UE4M3，并不再使用 PTS。

## 4. 从量化格式到 MAC 数据通路

### 4.1 从块量化矩阵乘法到 MAC

考虑沿 GEMM 归约维 K 对 A 和 W 进行块量化。对于一个输出元素，可将计算理解为多个块点积的累积：

$$
\hat{C}_{ij}=\sum_b S^A_{i,b}S^W_{b,j}\sum_{k\in b}q^A_{ik}q^W_{kj}
$$

Scale 可以从块内点积中提出来。硬件不需要给每个元素乘积分别乘尺度，而是先做低精度归约，再处理两个 Scale 的乘积。Fig. 3(a) 中 Scale Multiplier 放在 Reduction Tree 后面，就是这个计算关系的体现。

**B=16 与 N=4 不是同一个参数。** 前者决定多少元素共享一个 Scale，后者是 MAC 内部四路并行乘积。一个 16 元素块需要四组这样的乘积，不能把一次四路归约当成整个量化块已经处理完。

### 4.2 真正变化的硬件环节

![参数化 MAC 数据通路、SNAX 集成及自动化 co-design 流程](/assets/images/mx-like/original/fig-3.png)

*原文 Fig. 3（PDF 第 5 页）：参数化 MAC 数据通路、SNAX 集成及自动化 co-design 流程。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*

一个 MAC 的主要处理过程包括：

1. **Pre-processor**：拆分 Activation 与 Weight 的指数和尾数，形成四路元素乘积，根据预先确定的 Anchor 进行指数对齐。
2. **Reduction Tree**：对四路对齐后的乘积求和，得到 SoP（Sum of Products）。
3. **Scale Multiplier**：对具有尾数的共享尺度，增加乘法逻辑；对于 UE8M0，尺度乘积为 2 的整数次幂，可由指数调整及移位实现。
4. **Bi-directional Shifter 与 CPA**：将当前缩放项与上一轮部分和对齐，并通过 Carry-Propagation Adder 进行累加。
5. **LZD Normalizer 与 RNE Rounder**：通过前导零检测进行规格化，再执行 round-to-nearest-ties-to-even 舍入，将结果写回累加寄存器。

固定 Anchor 省掉了每组乘积之间的动态指数比较，但代价转移到了内部位宽上：必须同时容纳最大正常乘积和最小非正常乘积。Table 2 的 SoP 公式就是用来算这个范围的。

### 4.3 Table 2：25、32、41 bit 从哪里来

Chisel 生成器根据五个设计时参数 eA、mA、eW、mW、mS 产生专用 RTL。尺度指数宽度通过 eS=8−mS 确定（UE4M3 为比较用例外），其影响主要体现在指数控制路径，而非 Table 2 所列尾数位宽链。

设 Emax 为最大正常数指数，Esub 为最小非正常数的最低有效位对应指数，N 为并行乘积数量。Table 2（第 4 页）的位宽关系如下。

$$
\begin{aligned}
\mathrm{MantPre}&=(m_A+1)+(m_W+1)\\
\mathrm{Anchor}&=E_{\max}^A+E_{\max}^W+1+\log_2N+1\\
\mathrm{SoP}&=1+\mathrm{Anchor}+|E_{\mathrm{sub}}^A+E_{\mathrm{sub}}^W|\\
\mathrm{MantTerm}&=\mathrm{SoP}+2(m_S+1)+1\\
\mathrm{MantAcc}&=\mathrm{MantTerm}+8+1
\end{aligned}
$$

当 Scale 为 UE8M0 时，MantTerm 直接等于 SoP，不需要分数尺度乘法器。最后的 8+1 对应本文示例中 BF16 部分结果的有效数位及附加位。

以论文给出的 E4M3 Activation、E2M1 Weight、UE6M2 Scale 为例：

- E4M3 的最大正常指数为 8，最小非正常数为 2 的 −9 次幂。
- E2M1 的最大正常指数为 2，最小非正常数为 2 的 −1 次幂。
- 最大乘积的有效最高位位于 2 的 11 次幂，四路相加及符号需要额外预留 3 位，Anchor=14。
- 最小非正常乘积的指数为 −10，所以 SoP 覆盖 −10 至 14 的位置，共 25 bit。

$$
\begin{aligned}
\mathrm{MantPre}&=4+2=6\\
\mathrm{Anchor}&=8+2+1+2+1=14\\
\mathrm{SoP}&=1+14+10=25\\
\mathrm{MantTerm}&=25+2(2+1)+1=32\\
\mathrm{MantAcc}&=32+8+1=41
\end{aligned}
$$

**Table 2 是这篇论文硬件部分最值得保留的推导。** A/W 输入分别只有 8 和 4 bit，MantAcc 却达到 41 bit。指数范围从高低两端扩大 SoP；SoP 变宽后，后面的 Scale Multiplier 和累加器也跟着变宽。这解释了为什么不能只按输入位宽估计 MAC 面积，也解释了 Fig. 5(c) 中同一种 Scale 的额外面积会因 A/W 格式而不同。

## 5. SNAX 集成与自动化生成

### 5.1 NPU 系统结构

Fig. 3(b)（第 5 页）展示了 Tensor Core 与开源 SNAX NPU 的集成。SNAX 是以轻量级 Snitch RISC-V 核为控制端的计算集群，CPU 利用 CSR 指令配置加速器；多 Bank Scratchpad Memory 存放计算数据，Data Streamer 根据地址与步长配置产生访问流。

Tensor Core 包括 CSR Manager、参数化二维 PE Array 及 Re-quantization Unit。数据 Streamer 分别提供 Activation、Weight 和 A/W Scale 输入，并接收 Result 与 Result Scale 输出。计算单元负责点积，重新量化单元负责输出格式转换。这里的二维 PE 阵列不应直接等同于经典逐 PE 转发的 systolic array，原文并未将其定义为后者。

### 5.2 一个配置如何同时生成软硬件

Fig. 3(c) 的 Orchestrator 使用一组统一的设计时参数作为输入，包括 A/W 格式、Scale 格式、Workload 尺寸和 Tensor Core 空间并行维度。软件路径自动生成量化测试数据、参考输出、CSR 值和数据流映射，并编译为可执行 binary；另一路对实际 LLM 进行量化，测量 PPL。

硬件路径一方面生成专用 MAC 与 Tensor Core RTL，另一方面根据带宽等需求生成 SNAX Streamer、CSR Manager 等系统组件。软件 binary 和硬件 RTL 进行联合仿真，以验证数值一致性，再独立综合硬件以获得面积和功耗。最终将模型 PPL 与系统成本放在同一配置坐标下比较。

这个流程中需要区分两条验证路径：量化后的 LLM 在软件侧测 PPL，生成的 RTL 则与软件参考做数值一致性验证。不能把软件 Benchmark 理解为整个 LLM 都在 RTL 上完成了推理。Orchestrator 的实际价值是让两条路径使用同一个配置，省去逐个设计点手动推导位宽、CSR 和数据布局的工作。

## 6. 实验结果与取舍

### 6.1 实验设置

| 项目 | 配置 |
|---|---|
| LLM | Qwen2.5-3B、Qwen3-1.7B、Llama-3.2-1B、Gemma-3-1B |
| 数据集 | WikiText-2 完整测试集；C4 随机 256 条、每条 2048 token |
| 量化 Block Size | 16 |
| 软件 | 扩展 microxcaling 与 BitMoD，匹配硬件数值行为 |
| 工艺及电压 | TSMC 28 nm，0.8 V，TT |
| 频率 | 400 MHz |
| 综合与功耗工具 | Synopsys Design Compiler、PrimeTime PX |
| 功耗活动 | 2048 次 MAC 操作的门级仿真 |
| PE 阵列 | 4×16，共 64 PE；每 PE 四路乘积 |
| 系统测试数据 | Qwen2.5-3B 代表性 Transformer 层的真实 32×1024 tile |
| 固定计算吞吐 | 204.8 GOPS |
| 指标 | 相对 PPL 退化、系统面积、系统功耗及面积/能效 |

若每个 PE 每周期执行四次乘加，且一次乘加按两次运算计，固定吞吐的来源为：

$$
64\times4\times2\times400\ \mathrm{MHz}=204.8\ \mathrm{GOPS}
$$

这里的 204.8 GOPS 是固定计算吞吐。作者控制 PE 数量和频率不变，再看不同格式需要多少面积和功耗。这样比较较干净，但只能回答同吞吐条件下谁更省资源；不能直接回答同面积预算下谁的实际推理延迟更低。硬件数据来自综合和门级仿真，不是流片实测。

### 6.2 Fig. 4：增加位宽不一定提高精度

![四种模型在 WikiText-2 与 C4 上的相对 PPL 退化](/assets/images/mx-like/original/fig-4.png)

*原文 Fig. 4（PDF 第 5 页）：四种模型在 WikiText-2 与 C4 上的相对 PPL 退化。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*

Fig. 4（第 5 页）上半部分是 WikiText-2，下半部分是 C4；四组列分别为 A6W6、A4W4、A6W4、A8W4，每组比较四种尺度。颜色表示相对 PPL 退化而非绝对 PPL。该图将初步筛选扩展至四个模型和两个数据集。

在 A6W6 代表的较高精度区域，论文报告所比较的尺度平均 ΔPPL 接近，处于约 1.0–1.4% 的窄范围。A4W4 则表现出显著差异：UE8M0 的平均 ΔPPL 达到 45.0%，带尾数尺度能显著缓解退化。根据 Section 4.2 和 4.4 的汇总结果：

| 配置 | UE8M0 | UE5M3 | UE4M4 | UE4M3（NVFP4-like） |
|---|---:|---:|---:|---:|
| A4W4 | 45.0% | 18.4% | 17.9% | 22.9% |
| A6W4 | — | 9.9% | 8.8% | — |
| A8W4 | — | 6.1% | 16.0% | 19.2% |

表中仅列作者在正文中明确报告的数值，“—”不代表零，也不推测缺失结果。

Fig. 4 最反直觉的是 A6W4→A8W4：Activation 精度提高后，UE4M4 的平均退化反而由 8.8% 升至 16.0%。作者将其归因于 Qwen3-1.7B 后部层的激活异常值超出了四位指数 Scale 的范围。UE5M3 从 9.9% 降至 6.1%，说明在这里多一个指数位比多一个尾数位更有价值。若只比较 A4W4 的均值，容易错过这个区别。

### 6.3 Fig. 5：面积主要花在哪里

![MAC 面积分解、SoP 位宽及系统级面积功耗分布](/assets/images/mx-like/original/fig-5.png)

*原文 Fig. 5（PDF 第 6 页）：MAC 面积分解、SoP 位宽及系统级面积功耗分布。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*

Fig. 5(a) 中占面积最多的往往是 Accumulator（39–66%），而不是前端的元素乘法器。分数尺度乘法器在部分配置中也达到 36%。联系前面的 41 bit 推导，就能理解低精度输入为什么没有带来同比例的内部位宽缩减。

Fig. 5(b) 固定 UE8M0，横坐标为对齐后的 SoP 位宽，纵坐标为相对于 MXFP4 的面积与功耗。当位宽从 11 增至 67 bit 时，面积增至 4.9 倍，功耗增至 2.6 倍。面积主要跟随电路位宽，而动态功耗还取决于真实数值引起的开关活动。

Fig. 5(c) 进一步比较分数尺度相对 UE8M0 的增量面积。UE4M4 在较窄的 INT8×E2M1 上增加约 500 μm²，在 E5M2×E5M2 上增加约 1900 μm²，论文指出实际差距约 3.6 倍（图中数值为近似）。这验证了格式选择与乘法器成本的耦合关系。

Fig. 5(d) 则比较系统级面积及功耗。126 个配置中，有 60 个在两项指标上均优于传统 E4M3×E4M3、UE8M0 基线，其中 30 个同时采用非对称格式和分数尺度。三个代表配置如下：

| 配置 | Scale | 系统面积 (mm²) | 系统功耗 (mW) |
|---|---|---:|---:|
| A8W8（E4M3×E4M3） | UE8M0 | 0.708 | 64.5 |
| A6W4（E2M3×E2M1） | UE5M3 | 0.646 | 51.6 |
| A4W4（E2M1×E2M1） | UE8M0 | 0.606 | 38.3 |

只看这张表会选最后一行，因为面积和功耗最低。但 A4W4 + UE8M0 的平均 PPL 退化是 45.0%。第二行虽然多花了一部分面积，却仍比传统 FP8 基线省约 9% 面积、20% 功耗，而且精度更可接受。

### 6.4 Fig. 6：最低成本不等于最优配置

原文 Fig. 6（第 7 页）左图以系统面积为横轴，右图以系统功耗为横轴；纵轴均为四个模型在 WikiText-2 完整测试集上的平均相对 PPL 退化。每个点代表一种配置。图的另一横轴通过固定吞吐换算为面积效率或能效，因此越靠左意味着单位面积或单位功耗提供的吞吐越高，越靠下则意味着精度保持越好。

作者给出三个示例边缘部署预算：ΔPPL 不超过 20%，面积不超过 0.7 mm²，功耗不超过 60 mW。

![精度与系统面积、功耗的 Pareto 前沿及部署约束](/assets/images/mx-like/original/fig-6.png)

*原文 Fig. 6（PDF 第 7 页）：精度与系统面积、功耗的 Pareto 前沿及部署约束。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*

A4W4 + UE8M0 的硬件开销最小，但 ΔPPL=45.0% 超过精度预算；不含 PTS 的 NVFP4-like A4W4 配置同样因 22.9% 的退化不满足该示例约束。A6W4 + UE5M3 则同时满足上述预算（面积 0.646 mm²、功耗 51.6 mW、正文报告的退化 9.9%）。

在 A6W6 及以上的精度区域，分数尺度的精度收益有限，却可能增加最多 17% 系统面积及 22% 系统功耗，UE8M0 更具优势。进入 FP4 区域，分数尺度的精度收益成为主要因素；作者报告 UE5M3 相对 NVFP4-like 的 PPL 退化最多降低 25.3%，面积及功耗仅分别增加 0.06% 和 0.49%。这里的 25.3% 是相对退化的改善，不是绝对 PPL 下降 25.3 个百分点，且对照组不含 PTS。

所以不能把结论简化为 UE5M3 最好。对于较高精度，增加分数尺度乘法器可能不划算；对于 FP4，减少 PPL 退化才值得额外的硬件成本。图中的预算线改变后，可接受的配置也会改变。

## 7. 阅读后的分析与待验证问题

下面关注这套方法在 GEMM 建模中还能怎样使用，属于延伸分析，并非原文实验。

### 7.1 对 GEMM Mapping 建模的启发

对于 GEMM mapping，一个直接可借鉴的地方是修改访存模型。以往如果只用每元素 bit 数估计流量，Scale 数据就容易漏算；如果仅用输入位宽决定 MAC 能耗，内部对齐和累加器的开销又会被忽略。

若一个 M×K 的 Activation tile 和一个 K×N 的 Weight tile 均沿 K 维以 B 个元素为量化块，且 tile 从块边界开始、无额外填充，则理想输入流量可写为：

$$
\begin{aligned}
T_A&=MKb_A+M\lceil K/B\rceil b_S\\
T_W&=KNb_W+N\lceil K/B\rceil b_S
\end{aligned}
$$

其中 T 以 bit 计；这些是用于后续建模的简化推导，不是本文报告的流量模型。实际映射中还需考虑跨块 tile、总线打包、缓存驻留、重复加载和输出重新量化。

后续可以先做一个小实验：固定 A6W4，选择 UE8M0 与 UE5M3，在相同 GEMM 和 IS/WS/OS 下分别统计元素、Scale 的访问量，并用独立的硬件成本参数计算能耗。再改变 K 方向的 tile 大小，看 tile 跨越量化块边界时会不会重复加载 Scale。相比直接扩展成完整的精度–性能联合 DSE，这一步更容易验证模型是否正确。

### 7.2 固定吞吐实验的边界

我更关心固定面积条件下的比较。本文固定 64 PE、400 MHz 和 block size=16，能说明同计算吞吐下哪个配置更省资源；但如果把省下来的面积用于增加 PE 数或片上缓存，是否会改变最终 Pareto 前沿？原文的实验没有回答这个问题。运行时可变精度硬件的复用代价也不在逐格式专用 RTL 的比较范围内。

另一个边界是 PPL。Fig. 6 的纵轴是四个约 1–3B 模型在 WikiText-2 上的平均退化，并不是每个下游任务的正确率。系统功耗来自代表性张量的门级仿真，也不是完整 prefill/decode 的测量结果。若要将结论用于更大模型，需要重新验证模型精度、实际带宽和逐层异常值的影响。

## 8. 小结

这篇论文最值得记住的是 Table 2 和 Fig. 6 的联系。Scale 的尾数决定额外的乘法逻辑，A/W 的指数范围决定内部对齐位宽，两者共同改变实际面积和功耗。再将这些硬件数据与 PPL 对照，才能解释为什么 UE8M0 在较高精度下更合适，而 UE5M3 在 FP4 下更有竞争力。

## References

[1] Z. Zhao, R. Ao, S. Cuyckens, M. Verhelst, and C. Fang, “MX-like Tensor Core for LLM Inference with NPU Integration via Hardware-Software Co-Design Exploration,” ASP-DAC 2027, 8 pages. [arXiv:2610.26083v1](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"} · [PDF](https://arxiv.org/pdf/2610.26083v1){:target="_blank" rel="noopener noreferrer"} · [DOI: 10.1145/3840404.3848173](https://doi.org/10.1145/3840404.3848173){:target="_blank" rel="noopener noreferrer"}.

[2] [Author-released implementation](https://github.com/KULeuven-MICAS/MX-Like-for-LLM-Inference){:target="_blank" rel="noopener noreferrer"}（原文 Table 1 所列）。

图示直接裁剪自 [1] 的原始 PDF，保留原有数据、图例及坐标轴，按 CC BY 4.0 许可注明来源。本文的量化算例、存储流量推导和延伸研究分析均与原文实验结果区分标注。
