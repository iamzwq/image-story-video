// 英文、数字大约半个字宽。和 scripts/build_episode.py 的 caption_size 用同样的估算
export const textWidth = (text: string) => [...text].reduce((sum, ch) => sum + (ch.charCodeAt(0) < 128 ? 0.55 : 1), 0);

// 尽量少折行：从一行开始试，字号不小于 min 就用；折成几行时每行字数按平均算（配合 textWrap: balance）
export const fitText = (text: string, avail: number, max: number, min: number) => {
  const total = Math.max(textWidth(text), 1);
  for (let lines = 1; ; lines++) {
    const size = Math.min(max, (avail * 0.92) / Math.ceil(total / lines));
    if (size >= min || total / lines <= 1) {
      return size;
    }
  }
};
