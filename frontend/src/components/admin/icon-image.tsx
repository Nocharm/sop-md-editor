// 사전 아이콘의 그림 하나 — 인증 헤더로 받은 주소라 저장소(MediaLoader)를 거친다. 이름이 곁에 있거나 부르는 쪽이 말하므로 그림은 꾸밈이다.
import Image from "next/image";

import { buildIconImagePath } from "@/lib/api-preview";
import { useMediaUrl, type MediaLoader } from "@/lib/use-media-blobs";

interface IconImageProps {
  loader: MediaLoader;
  iconKey: string;
  size: number; // px
}

export function IconImage({ loader, iconKey, size }: IconImageProps) {
  const url = useMediaUrl(loader, buildIconImagePath(iconKey));
  // blob: 주소라 next/image가 최적화 없이 그대로 쓴다. 받기 전에는 같은 자리를 비워 둔다
  return url ? <Image src={url} alt="" width={size} height={size} className="shrink-0 object-contain" style={{ width: size, height: size }} /> : <span className="shrink-0" style={{ width: size, height: size }} />;
}
