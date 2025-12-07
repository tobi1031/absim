import numpy as np
import matplotlib.pyplot as plt

# 设置学术绘图样式
plt.rcParams.update({
    "font.size": 12,
    "font.family": "serif",
    "axes.labelsize": 13,
    "axes.titlesize": 14,
    "legend.fontsize": 12,
    "xtick.labelsize": 11,
    "ytick.labelsize": 11,
    "figure.figsize": (6, 4.5),
    "savefig.dpi": 600,
    "savefig.bbox": "tight"
})

# 定义参数
lambdas = [1/8, 1/4]
labels = [r'$\lambda = 1/8$', r'$\lambda = 1/4$']
colors = ['tab:blue', 'tab:orange']

# 生成 x 轴数据（覆盖到 99% 分位点以上）
x_max = 20  # 足够覆盖 λ=1/8 的尾部
x = np.linspace(0, x_max, 500)

# 创建图形
fig, ax = plt.subplots()

for lam, label, color in zip(lambdas, labels, colors):
    pdf = lam * np.exp(-lam * x)
    ax.plot(x, pdf, label=label, color=color, linewidth=2)

# 添加理想参考线（可选）
ax.axvline(x=8, color='tab:blue', linestyle=':', linewidth=1, alpha=0.7)
ax.axvline(x=4, color='tab:orange', linestyle=':', linewidth=1, alpha=0.7)

# 标签与图例
ax.set_xlabel('Time $x$')
ax.set_ylabel('Probability Density $f(x)$')
ax.set_title('PDF of Exponential Distributions')
ax.legend()
ax.grid(True, linestyle='--', linewidth=0.5, alpha=0.7)
ax.set_xlim(0, x_max)

# 保存为 PDF 和 PNG
fig.savefig("exponential_pdf_comparison.pdf")
fig.savefig("exponential_pdf_comparison.png")

print("Figures saved as 'exponential_pdf_comparison.pdf' and '.png'")
plt.show()