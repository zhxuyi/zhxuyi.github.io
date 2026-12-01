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

## 1. Background and Motivation

LLM 从数据中心向边缘 NPU 迁移时，模型权重存储、激活传输、计算单元面积及功耗均成为约束。将 FP16/BF16 数值转换为更低位宽的数据类型能够减少这些成本，但如果量化粒度过粗或数值动态范围不足，就可能造成显著的模型精度损失。

本文关注 Block-scaled Quantization（块缩放量化）中的一个尚未充分探索的设计空间。OCP MX 使用仅由指数构成的 UE8M0 共享尺度，NVIDIA NVFP4 则使用带尾数的 UE4M3 块尺度，并额外引入 FP32 的 Per-Tensor Scale（PTS）。前者便于硬件实现，后者能够更细致地调整量化尺度。已有工作通常固定其中一个尺度格式，或仅考察 FP4 下的少数配置，未系统研究 Scale、Activation 和 Weight 三者之间的交互。

因此，本文不是单纯提出一种更低位宽的数据格式，也不是简单设计一个新的通用矩阵乘法加速器，而是通过格式搜索、专用 MAC 数据通路生成、NPU 集成与模型精度评估，寻找精度和硬件成本之间的 Pareto 最优配置。



![MX-like 三维设计空间与自动化软硬件联合探索框架](/assets/images/mx-like/original/fig-1.png)

*原文 Fig. 1（PDF 第 1 页）：MX-like 三维设计空间与自动化软硬件联合探索框架。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*



## 2. Block-scaled Quantization and Related Work

### 2.1 块缩放量化的基本原理

对于一组连续的高精度数值，使用同一个正数尺度 S 和一组低位宽元素 q 来表示原数据。设第 b 个块包含 B 个元素：

$$
\hat{x}_{b,i}=S_b q_{b,i},\qquad i=1,\ldots,B
$$

论文使用向上舍入的尺度选择方法，先由块中绝对值最大值和元素格式的最大可表示值确定理想尺度：

$$
S_b^*=\frac{\max_i|x_{b,i}|}{Q_{\max}},\qquad
S_b=\operatorname{RoundUp}_{\mathrm{scale}}(S_b^*)
$$

在选定尺度后，元素可以理解为对 x/S 进行目标格式量化，重建值再乘回 S。论文所有精度评估统一采用块大小 16，以匹配 NVFP4 的比较设置。这里的 block 是共享量化尺度的数据组，不等同于矩阵映射中的 tile；一个 GEMM tile 可以包含多个量化 block。

对于每元素 4 bit、每 16 元素共享一个 8 bit scale 的配置，仅考虑数据编码本身，平均存储位宽为：

$$
b_{\mathrm{eff}}=4+\frac{8}{16}=4.5\ \mathrm{bit/element}
$$

该计算未包含 PTS、填充、对齐及系统控制开销，是根据格式定义得到的理论存储成本，而非论文测得的系统流量。

### 2.2 MX、NVFP4 与 MX-like 的区别

| 格式 | 块尺度 | 特点 |
|---|---|---|
| OCP MX | UE8M0 | 尺度为 2 的整数次幂，指数范围大，但尺度粒度较粗 |
| NVFP4 | UE4M3 + FP32 PTS | 块尺度可取非整数次幂，额外使用张量级尺度 |
| NVFP4-like（NV） | UE4M3，不含 PTS | 本文用于隔离块尺度格式影响的对照 |
| MX-like | UE8M0 至 UE0M8 的无符号尺度家族 | 将全部 8 bit 分配给指数及尾数，并允许非对称 W/A 精度 |

本文使用的 UE8M0、UE4M3 等符号表示共享尺度的数据格式，而不是被量化的 FP4/FP6/FP8 元素格式。NVFP4 的 UE4M3 保留了用于与 FP8 对齐的未使用符号位；本文考察将该位用于指数或尾数后的 UE5M3、UE4M4 等格式。

Table 1（第 2 页）从设计空间搜索、尺度格式、非对称 W/A、硅成本及 NPU 集成五方面比较已有工作。固定功能 MX datapath、运行时精度可扩展 datapath、复制多个计算单元的方案各有优势，但前者不能覆盖广泛格式，后两者的资源复用或复制会掩盖单一格式自身的实现成本。本文为每个配置单独生成 RTL，以统一微架构进行比较，而非实现一块能够在运行时切换全部格式的 Tensor Core。

## 3. MX-like Design Space Characterization

### 3.1 三维设计空间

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

在正常数的同一指数区间内，m=0、3、4 的尾数相对步长分别为 1、1/8、1/16。增加尾数位可提高尺度的局部分辨率，增加指数位则可扩展全局动态范围。

### 3.2 量化算例：共享尺度为何重要

以下为解释量化原理的自构造例子，不是作者的模型实验。取一个包含 16 个元素的块，其最大绝对值为 9，其中一个元素为 4.5；FP4 E2M1 最大有限值为 6，理想尺度为 9/6=1.5。

UE8M0 仅能取 2 的整数次幂，向上舍入后得到 S=2。4.5/2=2.25，若采用最近值舍入，则量化到 FP4 的 2，重建为 4。对于能够精确表示 1.5 的分数尺度，4.5/1.5=3，量化及重建后仍为 4.5。

| 项目 | UE8M0 | 可表示 1.5 的分数尺度 |
|---|---:|---:|
| 理想尺度 | 1.5 | 1.5 |
| 实际尺度 | 2 | 1.5 |
| 原元素 | 4.5 | 4.5 |
| FP4 量化元素 | 2 | 3 |
| 重建值 | 4 | 4.5 |

该例说明分数尺度可以减轻尺度自身舍入带来的误差，但不能保证所有元素都可精确重建，也不能消除异常值对块内其他元素的影响。

### 3.3 对称与非对称精度

Activation 往往存在明显异常值和长尾分布，而 Weight 更接近高斯分布。固定低精度 Weight，并提高 Activation 的精度，可能比同时提高两者位宽更合适。例如 A6W4 表示 6 bit 激活与 4 bit 权重；本文的代表配置为 Activation E2M3、Weight E2M1。

### 3.4 初步搜索与空间裁剪

![不同共享尺度下对称及非对称格式的相对 PPL 退化](/assets/images/mx-like/original/fig-2.png)

*原文 Fig. 2（PDF 第 3 页）：不同共享尺度下对称及非对称格式的相对 PPL 退化。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*



Fig. 2（第 3 页）使用 Qwen2.5-3B 和 Llama-3.2-1B，在 WikiText-2 上抽取 30 条长度 2048 token 的序列进行初步搜索。作者使用相对困惑度退化（Relative PPL degradation），即论文 Eq. (2)：

$$
\Delta\mathrm{PPL}\%=\frac{\mathrm{PPL}-\mathrm{PPL}_{\mathrm{base}}}{\mathrm{PPL}_{\mathrm{base}}}\times100\%
$$

PPL_base 为相应模型的全精度基线；ΔPPL 越低表示量化后语言建模能力保持得越好。Fig. 2 中 OVF 表示 ΔPPL 超过 40% 的配置，不是对每一个此类配置都单独证明发生了数值溢出。

Fig. 2(a) 比较对称格式，指数位少于 4 的尺度在大多数配置中表现较差，因为动态范围不足。Fig. 2(b) 固定 FP4 Weight，改变 Activation 精度和 Scale，分数尺度与非对称精度均可明显改善 FP4 场景。该图同时显示，在所测设置中引入 FP32 PTS 带来的额外精度收益有限，而按作者的实现分析需要两次额外全张量遍历。由此，作者将后续候选尺度缩小至 UE8M0、UE7M1、UE6M2、UE5M3、UE4M4 与 UE4M3，并不再使用 PTS。

## 4. Parameterized MAC Datapath

### 4.1 从块量化矩阵乘法到 MAC

考虑沿 GEMM 归约维 K 对 A 和 W 进行块量化。对于一个输出元素，可将计算理解为多个块点积的累积：

$$
\hat{C}_{ij}=\sum_b S^A_{i,b}S^W_{b,j}\sum_{k\in b}q^A_{ik}q^W_{kj}
$$

因为块内元素共享尺度，所以可以先执行低精度点积，再将部分和乘以 Activation 与 Weight 尺度的乘积。这比对每一对元素单独应用尺度更有利于复用尺度计算。

必须区分 block size B=16 和 Fig. 3(a) 的四路乘积归约 N=4。前者是量化组织方式，后者是 MAC 内部的空间并行度；在连续处理一个块时需要正确管理尺度及累积状态，不能将一次四路归约误认为整个 16 元素块已经计算完成。

### 4.2 数据通路结构



![参数化 MAC 数据通路、SNAX 集成及自动化 co-design 流程](/assets/images/mx-like/original/fig-3.png)

*原文 Fig. 3（PDF 第 5 页）：参数化 MAC 数据通路、SNAX 集成及自动化 co-design 流程。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*



一个 MAC 的主要处理过程包括：

1. **Pre-processor**：拆分 Activation 与 Weight 的指数和尾数，形成四路元素乘积，根据预先确定的 Anchor 进行指数对齐。
2. **Reduction Tree**：对四路对齐后的乘积求和，得到 SoP（Sum of Products）。
3. **Scale Multiplier**：对具有尾数的共享尺度，增加乘法逻辑；对于 UE8M0，尺度乘积为 2 的整数次幂，可由指数调整及移位实现。
4. **Bi-directional Shifter 与 CPA**：将当前缩放项与上一轮部分和对齐，并通过 Carry-Propagation Adder 进行累加。
5. **LZD Normalizer 与 RNE Rounder**：通过前导零检测进行规格化，再执行 round-to-nearest-ties-to-even 舍入，将结果写回累加寄存器。

传统浮点点积需要根据各乘积指数进行对齐。本文使用设计时由格式范围确定的固定 Anchor，避免每一组乘积之间动态比较指数，但需要足够的内部位宽覆盖最大正常乘积与最小非正常乘积之间的范围。

### 4.3 参数化位宽推导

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

这组计算表明，即使输入元素只有 8 bit 和 4 bit，内部累加路径也可能达到 41 bit。指数位宽同时决定可表示的最大值和最小值，从两端扩大归约树的对齐范围。分数尺度乘法器又直接作用于 SoP，因此其额外硬件成本依赖 A/W 格式，而不是一个可以独立固定的常数。

## 5. SNAX Integration and Automated Co-design

### 5.1 NPU 系统结构

Fig. 3(b)（第 5 页）展示了 Tensor Core 与开源 SNAX NPU 的集成。SNAX 是以轻量级 Snitch RISC-V 核为控制端的计算集群，CPU 利用 CSR 指令配置加速器；多 Bank Scratchpad Memory 存放计算数据，Data Streamer 根据地址与步长配置产生访问流。

Tensor Core 包括 CSR Manager、参数化二维 PE Array 及 Re-quantization Unit。数据 Streamer 分别提供 Activation、Weight 和 A/W Scale 输入，并接收 Result 与 Result Scale 输出。计算单元负责点积，重新量化单元负责输出格式转换。这里的二维 PE 阵列不应直接等同于经典逐 PE 转发的 systolic array，原文并未将其定义为后者。

### 5.2 软件与硬件联合生成

Fig. 3(c) 的 Orchestrator 使用一组统一的设计时参数作为输入，包括 A/W 格式、Scale 格式、Workload 尺寸和 Tensor Core 空间并行维度。软件路径自动生成量化测试数据、参考输出、CSR 值和数据流映射，并编译为可执行 binary；另一路对实际 LLM 进行量化，测量 PPL。

硬件路径一方面生成专用 MAC 与 Tensor Core RTL，另一方面根据带宽等需求生成 SNAX Streamer、CSR Manager 等系统组件。软件 binary 和硬件 RTL 进行联合仿真，以验证数值一致性，再独立综合硬件以获得面积和功耗。最终将模型 PPL 与系统成本放在同一配置坐标下比较。

这套方法的核心是将配置本身作为唯一参数来源，使软件量化、数据布局、硬件位宽和验证参考不会因人工重复配置而出现不一致。模型精度 Benchmark 与 RTL co-simulation 属于不同验证层次；论文并未声明在 RTL 上执行了所有模型的完整推理以获取端到端延迟。

## 6. Experimental Evaluation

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

所有配置使用相同 PE 数量、时钟频率和算术吞吐。这样主要比较格式所需硬件资源和数值效果，而不是利用缩小 PE 后增加阵列规模来比较性能。上述是综合与仿真评估，不是实测芯片数据。

### 6.2 Accuracy Characterization（Fig. 4）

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

UE4M4 在部分 FP4 配置上精度略优，但 UE5M3 具有更大的动态范围。Qwen3-1.7B 的后部层存在激活异常值；当 Activation 使用 MXINT8 时，四位指数的 UE4M4 与 UE4M3 无法充分覆盖其所需尺度范围，精度反而下降，而 UE5M3 保持了更好的鲁棒性。因此，不能只凭元素位宽判断量化精度，也不能简单认为尾数越多越好。

### 6.3 Hardware Cost Evaluation（Fig. 5）

![MAC 面积分解、SoP 位宽及系统级面积功耗分布](/assets/images/mx-like/original/fig-5.png)

*原文 Fig. 5（PDF 第 6 页）：MAC 面积分解、SoP 位宽及系统级面积功耗分布。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*



Fig. 5(a) 对五种配置进行 MAC 面积分解。Accumulator 通常占最大比例（39–66%），分数尺度乘法器在某些配置中达到 36%。降低输入位宽并不能保证累加器同比缩小；Scale Multiplier 也不是独立于 SoP 的固定开销。

Fig. 5(b) 固定 UE8M0，横坐标为对齐后的 SoP 位宽，纵坐标为相对于 MXFP4 的面积与功耗。当位宽从 11 增至 67 bit 时，面积增至 4.9 倍，功耗增至 2.6 倍。面积主要跟随电路位宽，而动态功耗还取决于真实数值引起的开关活动。

Fig. 5(c) 进一步比较分数尺度相对 UE8M0 的增量面积。UE4M4 在较窄的 INT8×E2M1 上增加约 500 μm²，在 E5M2×E5M2 上增加约 1900 μm²，论文指出实际差距约 3.6 倍（图中数值为近似）。这验证了格式选择与乘法器成本的耦合关系。

Fig. 5(d) 则比较系统级面积及功耗。126 个配置中，有 60 个在两项指标上均优于传统 E4M3×E4M3、UE8M0 基线，其中 30 个同时采用非对称格式和分数尺度。三个代表配置如下：

| 配置 | Scale | 系统面积 (mm²) | 系统功耗 (mW) |
|---|---|---:|---:|
| A8W8（E4M3×E4M3） | UE8M0 | 0.708 | 64.5 |
| A6W4（E2M3×E2M1） | UE5M3 | 0.646 | 51.6 |
| A4W4（E2M1×E2M1） | UE8M0 | 0.606 | 38.3 |

相比传统 FP8 基线，A6W4 + UE5M3 约减少 9% 面积和 20% 功耗。但最小面积及功耗的 A4W4 + UE8M0 精度退化严重，不能单独依据硬件成本确定最优设计点。

### 6.4 Hardware–Software Co-analysis（Fig. 6）

原文 Fig. 6（第 7 页）左图以系统面积为横轴，右图以系统功耗为横轴；纵轴均为四个模型在 WikiText-2 完整测试集上的平均相对 PPL 退化。每个点代表一种配置。图的另一横轴通过固定吞吐换算为面积效率或能效，因此越靠左意味着单位面积或单位功耗提供的吞吐越高，越靠下则意味着精度保持越好。

作者给出三个示例边缘部署预算：ΔPPL 不超过 20%，面积不超过 0.7 mm²，功耗不超过 60 mW。



![精度与系统面积、功耗的 Pareto 前沿及部署约束](/assets/images/mx-like/original/fig-6.png)

*原文 Fig. 6（PDF 第 7 页）：精度与系统面积、功耗的 Pareto 前沿及部署约束。来源：Zhao et al., ASP-DAC 2027，[论文原文](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"}，CC BY 4.0，仅裁剪。*



A4W4 + UE8M0 的硬件开销最小，但 ΔPPL=45.0% 超过精度预算；不含 PTS 的 NVFP4-like A4W4 配置同样因 22.9% 的退化不满足该示例约束。A6W4 + UE5M3 则同时满足上述预算（面积 0.646 mm²、功耗 51.6 mW、正文报告的退化 9.9%）。

在 A6W6 及以上的精度区域，分数尺度的精度收益有限，却可能增加最多 17% 系统面积及 22% 系统功耗，UE8M0 更具优势。进入 FP4 区域，分数尺度的精度收益成为主要因素；作者报告 UE5M3 相对 NVFP4-like 的 PPL 退化最多降低 25.3%，面积及功耗仅分别增加 0.06% 和 0.49%。这里的 25.3% 是相对退化的改善，不是绝对 PPL 下降 25.3 个百分点，且对照组不含 PTS。

论文给出的推荐方案依赖所采用的模型、数据集、块大小、微架构和资源预算。Pareto 前沿不是单一的全局最优点；不应将 UE5M3 理解为所有量化场景中都最佳的尺度格式。

## 7. Discussion

以下是基于论文结果的延伸分析，不属于作者已经完成的实验。

### 7.1 对 GEMM 性能与 Mapping 建模的启发

传统 GEMM 分析模型通常将数据类型简化为每元素若干字节、每次 MAC 的固定能耗。本文表明，块量化引入了额外的尺度元数据和不同内部位宽。在分析带宽和能耗时，数据类型应该至少描述 A/W 元素位宽、尺度位宽、块大小、尺度布局及累加精度。

若一个 M×K 的 Activation tile 和一个 K×N 的 Weight tile 均沿 K 维以 B 个元素为量化块，且 tile 从块边界开始、无额外填充，则理想输入流量可写为：

$$
\begin{aligned}
T_A&=MKb_A+M\lceil K/B\rceil b_S\\
T_W&=KNb_W+N\lceil K/B\rceil b_S
\end{aligned}
$$

其中 T 以 bit 计；这些是用于后续建模的简化推导，不是本文报告的流量模型。实际映射中还需考虑跨块 tile、总线打包、缓存驻留、重复加载和输出重新量化。

硬件成本同样不应仅按输入位宽线性缩放。可以将一个计算配置表示为 (eA,mA,eW,mW,mS,B)，再依据综合数据或经验证的近似模型得到 MAC 能耗、片上容量及带宽参数。将它们与 IS/WS/OS、tile size 和存储层级联合搜索，有机会获得更完整的精度–性能–能耗 Pareto 前沿。

### 7.2 实验边界与后续问题

本文固定了量化块大小、64 PE 空间并行度以及 400 MHz 时钟约束，便于公平比较格式成本，但并未探索同等面积下通过增加 PE 数量获得的吞吐收益。运行时可变精度硬件的复用代价也不是本次逐格式专用 RTL 实验的评估对象。

精度主要由语言建模 PPL 衡量，不能直接替代下游问答、推理和生成质量评估。模型尺寸集中在约 1–3B，结果需要在更大规模模型、更多任务及不同量化块大小下继续验证。系统功耗基于门级仿真及代表性张量，不等同于真实设备的完整 prefill/decode 能耗或延迟。后续工作可以进一步探索带硬件约束的逐层混合格式策略，以及量化配置与 tiling、dataflow 的联合优化。

## 8. Conclusion

本文的主要价值在于将低精度数值格式与硬件数据通路实现建立了直接联系：共享尺度的指数与尾数分配决定数值精度，A/W 的指数范围影响对齐和累加位宽，分数尺度乘法器的面积又受到 SoP 位宽的影响。通过统一配置生成软件和硬件，并将模型困惑度与系统硅成本联合评估，作者得到面向不同精度区域的格式选择原则。较高精度区域优先考虑 UE8M0 的硬件效率；FP4 区域则值得选择更细粒度的尺度和非对称 A/W 精度，其中 UE5M3 是论文推荐的鲁棒折中。

## References

[1] Z. Zhao, R. Ao, S. Cuyckens, M. Verhelst, and C. Fang, “MX-like Tensor Core for LLM Inference with NPU Integration via Hardware-Software Co-Design Exploration,” ASP-DAC 2027, 8 pages. [arXiv:2610.26083v1](https://arxiv.org/abs/2610.26083v1){:target="_blank" rel="noopener noreferrer"} · [PDF](https://arxiv.org/pdf/2610.26083v1){:target="_blank" rel="noopener noreferrer"} · [DOI: 10.1145/3840404.3848173](https://doi.org/10.1145/3840404.3848173){:target="_blank" rel="noopener noreferrer"}.

[2] [Author-released implementation](https://github.com/KULeuven-MICAS/MX-Like-for-LLM-Inference){:target="_blank" rel="noopener noreferrer"}（原文 Table 1 所列）。

图示直接裁剪自 [1] 的原始 PDF，保留原有数据、图例及坐标轴，按 CC BY 4.0 许可注明来源。本文的量化算例、存储流量推导和延伸研究分析均与原文实验结果区分标注。
