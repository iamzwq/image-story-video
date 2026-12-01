// import 字体文件得到的是它打包后的网址
declare module "*.otf" {
  const url: string;
  export default url;
}
