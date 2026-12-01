import { loadFont } from "@remotion/fonts";
// 字体随视频模板一起打包（Remotion 和网页版的 Vite 都会把它复制到输出目录），public 文件夹里只放各集的素材
import sansUrl from "../public/fonts/NotoSansSC-Bold.otf";
import serifUrl from "../public/fonts/NotoSerifSC-Bold.otf";

// 思源黑体 / 思源宋体（SIL OFL 协议，可免费商用）。微软雅黑等系统字体商用需要授权，所以不用。
loadFont({ family: "StorySans", url: sansUrl, weight: "700" });
loadFont({ family: "StorySerif", url: serifUrl, weight: "700" });

export const SANS = '"StorySans", sans-serif';
export const SERIF = '"StorySerif", serif';
