// 새 문서 화면의 그림 여섯 — 앞으로 할 일을 글 대신 보여 준다(설계 S31). 장식이라 읽는 기계에는 숨기고, 뜻은 곁의 제목과 한 줄이 말한다. 색은 토큰만, 그림 속 낱말은 화면 언어를 따른다.
"use client";

import type { ReactNode } from "react";

import { useT } from "@/lib/i18n";

function Canvas({ children }: { children: ReactNode }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 210 126" className="block w-full bg-sunken">
      {children}
    </svg>
  );
}

function Paper({ x, y, width, height }: { x: number; y: number; width: number; height: number }) {
  return (
    <>
      <rect x={x + 1} y={y + 2} width={width} height={height} rx="2" className="fill-ink opacity-[0.07]" />
      <rect x={x} y={y} width={width} height={height} rx="2" className="fill-surface stroke-line-2" />
    </>
  );
}

const LINE_TONES = { faint: "fill-line-2", dark: "fill-ink-2", accent: "fill-accent", mark: "fill-status-draft-ink" } as const;

function Line({ x, y, width, tone = "faint", thick = 4 }: { x: number; y: number; width: number; tone?: keyof typeof LINE_TONES; thick?: number }) {
  return <rect x={x} y={y} width={width} height={thick} rx={thick / 2} className={LINE_TONES[tone]} />;
}

function Table({ x, y, width, height, columns = 3 }: { x: number; y: number; width: number; height: number; columns?: number }) {
  const row = height / 3;
  const inner = Array.from({ length: columns - 1 }, (_, index) => `M${x + (width / columns) * (index + 1)} ${y}v${height}`).join("");
  return (
    <g className="fill-none stroke-ink-4">
      <rect x={x} y={y} width={width} height={height} className="fill-surface" />
      <rect x={x} y={y} width={width} height={row} className="fill-hover" />
      <path d={`${inner}M${x} ${y + row}h${width}M${x} ${y + row * 2}h${width}`} />
    </g>
  );
}

function Word({ x, y, size = 9, tone = "fill-ink", weight = "font-bold", anchor = "start", children }: { x: number; y: number; size?: number; tone?: string; weight?: string; anchor?: "start" | "middle"; children: ReactNode }) {
  return (
    <text x={x} y={y} fontSize={size} textAnchor={anchor} className={`${tone} ${weight}`}>
      {children}
    </text>
  );
}

function Arrow({ x, y }: { x: number; y: number }) {
  return <path d={`M${x} ${y}h14M${x + 10} ${y - 4}l4 4-4 4`} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="fill-none stroke-accent" />;
}

function Done({ x, y }: { x: number; y: number }) {
  return (
    <>
      <circle cx={x} cy={y} r="11" strokeWidth="3" className="fill-status-published-ink stroke-sunken" />
      <path d={`M${x - 4.5} ${y}l3.2 3.2 6-6.4`} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="fill-none stroke-surface" />
    </>
  );
}

export function WritePicture() {
  const t = useT();
  const [purpose, scope] = [t("new-doc.pic.purpose"), t("new-doc.pic.scope")];
  return (
    <Canvas>
      <rect x="14" y="16" width="86" height="94" rx="3" className="fill-surface stroke-line-2" />
      <Word x={22} y={35} size={10} tone="fill-accent">1</Word>
      <Word x={31} y={35} tone="fill-ink-4" weight="">#</Word>
      <Word x={39} y={35} size={10}>{purpose}</Word>
      <Line x={31} y={44} width={56} />
      <Line x={31} y={53} width={44} />
      <Word x={22} y={74} size={10} tone="fill-accent">2</Word>
      <Word x={31} y={74} tone="fill-ink-4" weight="">#</Word>
      <Word x={39} y={74} size={10}>{scope}</Word>
      <Line x={31} y={83} width={38} />
      <rect x="71" y="80" width="1.6" height="10" className="fill-accent" />
      <Arrow x={105} y={63} />
      <Paper x={124} y={12} width={72} height={102} />
      <path d="M131 19h58v9h-58zM147 19v9M178 19v9" className="fill-none stroke-ink-4" />
      <Word x={131} y={43} size={8.5}>{`1 ${purpose}`}</Word>
      <Line x={136} y={48} width={46} thick={3} />
      <Line x={136} y={54} width={36} thick={3} />
      <Word x={131} y={72} size={8.5}>{`2 ${scope}`}</Word>
      <Line x={136} y={77} width={32} thick={3} />
      <Table x={136} y={85} width={46} height={20} />
    </Canvas>
  );
}

export function ReviewPicture() {
  const t = useT();
  return (
    <Canvas>
      <Paper x={26} y={12} width={84} height={102} />
      <Word x={34} y={30}>{`4.1 ${t("new-doc.pic.prepare")}`}</Word>
      <Line x={39} y={37} width={58} />
      <rect x="37" y="45" width="50" height="9" rx="2" className="fill-review-mark" />
      <Line x={39} y={47.5} width={46} tone="mark" />
      <Line x={39} y={60} width={52} />
      <Word x={34} y={80}>{`4.2 ${t("new-doc.pic.clean")}`}</Word>
      <Line x={39} y={87} width={58} />
      <Line x={39} y={96} width={40} />
      <path d="M92 50h18" strokeDasharray="2 2.5" className="stroke-status-draft-ink" />
      <path d="M112 32h72a4 4 0 0 1 4 4v30a4 4 0 0 1-4 4h-58l-8 8v-8h-6a4 4 0 0 1-4-4V36a4 4 0 0 1 4-4z" className="fill-surface stroke-status-draft-ink" />
      <path d="M121 46.4a3.4 3.4 0 1 0 0-6.8 3.4 3.4 0 0 0 0 6.8zM115.5 52c.6-3 2.8-4.4 5.5-4.4s4.9 1.4 5.5 4.4" strokeWidth="1.2" className="fill-none stroke-ink-2" />
      <Line x={133} y={40} width={44} tone="dark" thick={3.5} />
      <Line x={133} y={49} width={34} />
      <Line x={115} y={59} width={60} />
      <rect x="134" y="84" width="54" height="19" rx="3" className="fill-primary" />
      <Word x={161} y={97} size={9.5} tone="fill-on-primary" weight="font-semibold" anchor="middle">{t("new-doc.pic.accept")}</Word>
    </Canvas>
  );
}

export function ConfirmPicture() {
  const t = useT();
  return (
    <Canvas>
      <Paper x={42} y={14} width={66} height={88} />
      <Paper x={26} y={24} width={66} height={88} />
      <rect x="33" y="31" width="19" height="11" rx="2" className="fill-primary" />
      <Word x={42.5} y={39.5} size={7.5} tone="fill-on-primary" anchor="middle">PDF</Word>
      <Line x={33} y={50} width={50} thick={3} />
      <Line x={33} y={57} width={42} thick={3} />
      <Table x={33} y={66} width={50} height={20} />
      <Line x={33} y={93} width={46} thick={3} />
      <Line x={33} y={100} width={30} thick={3} />
      <Done x={92} y={106} />
      <Arrow x={119} y={63} />
      <rect x="144" y="40" width="50" height="46" rx="4" strokeWidth="1.3" className="fill-surface stroke-ink" />
      <Word x={169} y={60} size={11} anchor="middle">EQUIS</Word>
      <Word x={169} y={74} size={8.5} tone="fill-ink-3" weight="" anchor="middle">{t("new-doc.pic.approve")}</Word>
    </Canvas>
  );
}

export function ReadPicture() {
  return (
    <Canvas>
      <path d="M24 24h42l14 14v64H24zM66 24v14h14" strokeWidth="1.3" className="fill-surface stroke-ink" />
      <Word x={52} y={74} size={26} anchor="middle">W</Word>
      <Word x={52} y={90} size={8} tone="fill-ink-3" weight="" anchor="middle">.docx</Word>
      <Arrow x={91} y={63} />
      <rect x="116" y="14" width="48" height="26" rx="3" className="fill-surface stroke-line-2" />
      <Word x={123} y={30.5} size={10} tone="fill-accent">4.1</Word>
      <Line x={141} y={25} width={18} tone="dark" />
      <rect x="116" y="44" width="48" height="30" rx="3" className="fill-surface stroke-line-2" />
      <Table x={124} y={50} width={32} height={18} columns={2} />
      <rect x="116" y="78" width="48" height="30" rx="3" className="fill-surface stroke-line-2" />
      <path d="M124 84h32v18h-32zM126 100l8-8 6 6 5-4 9 6" className="fill-none stroke-ink-2" />
      <circle cx="147" cy="89" r="1.8" className="fill-ink-2" />
      <rect x="170" y="14" width="30" height="94" rx="3" className="fill-surface stroke-line-2" />
      <g className="fill-surface stroke-ink-2">
        <path d="M185 44v6M185 60v6M193 55h3v15h-3" className="fill-none" />
        <rect x="177" y="38" width="16" height="6" rx="3" />
        <path d="M185 50l8 5-8 5-8-5z" />
        <rect x="177" y="66" width="16" height="7" />
      </g>
    </Canvas>
  );
}

export function LookPicture() {
  const t = useT();
  return (
    <Canvas>
      <Paper x={20} y={12} width={100} height={102} />
      <rect x="28" y="20" width="20" height="11" rx="2" className="fill-accent-soft" />
      <Word x={38} y={28.5} size={7.5} tone="fill-accent-soft-ink" anchor="middle">EN</Word>
      <rect x="51" y="20" width="20" height="11" rx="2" className="fill-primary" />
      <Word x={61} y={28.5} size={7.5} tone="fill-on-primary" anchor="middle">KO</Word>
      <Word x={28} y={48}>{`4.1 ${t("new-doc.pic.prepare")}`}</Word>
      <Line x={34} y={55} width={72} />
      <rect x="32" y="64" width="15" height="15" rx="2.5" strokeDasharray="2.5 2" className="fill-status-draft-bg stroke-status-draft-ink" />
      <Word x={39.5} y={75} size={10} tone="fill-status-draft-ink" anchor="middle">?</Word>
      <Line x={52} y={69.5} width={50} />
      <Line x={34} y={87} width={66} />
      <Line x={34} y={97} width={48} />
      <path d="M104 71.5h30" strokeDasharray="2 2.5" className="stroke-status-draft-ink" />
      <rect x="134" y="40" width="60" height="56" rx="4" className="fill-surface stroke-line-2" />
      <Word x={141} y={53} size={8} weight="font-semibold">{t("new-doc.pic.which-icon")}</Word>
      <rect x="141" y="60" width="13.5" height="13.5" rx="2" className="fill-accent-soft stroke-accent" />
      <path d="M144.5 66.5h6.5V71h-6.5zM145.9 66.5V65a1.85 1.85 0 0 1 3.7 0v1.5" className="fill-none stroke-accent-soft-ink" />
      <g className="fill-surface stroke-line-2">
        <rect x="157.5" y="60" width="13.5" height="13.5" rx="2" />
        <rect x="174" y="60" width="13.5" height="13.5" rx="2" />
      </g>
      <path d="M164.25 69.95a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4zM177.75 70.5l3-6 3 6z" className="fill-none stroke-ink-3" />
      <rect x="141" y="79" width="30" height="11" rx="2" className="fill-primary" />
      <Word x={156} y={87} size={7} tone="fill-on-primary" weight="font-medium" anchor="middle">{t("new-doc.pic.choose")}</Word>
    </Canvas>
  );
}

export function SidePicture() {
  return (
    <Canvas>
      <rect x="16" y="14" width="86" height="98" rx="3" className="fill-surface stroke-line-2" />
      <Word x={24} y={32} size={10} tone="fill-accent">4.1</Word>
      <Line x={42} y={26.5} width={34} tone="dark" />
      <Line x={32} y={42} width={58} />
      <rect x="22" y="53" width="74" height="16" rx="2" className="fill-accent-soft" />
      <Line x={32} y={59} width={52} tone="accent" />
      <Line x={32} y={79} width={56} />
      <Line x={32} y={91} width={40} />
      <rect x="110" y="14" width="86" height="98" className="fill-desk" />
      <Paper x={118} y={20} width={70} height={92} />
      <path d="M124 26h58v9h-58zM142 26v9" className="fill-none stroke-ink-4" />
      <Line x={124} y={42} width={52} thick={3} />
      <rect x="122" y="50" width="62" height="13" strokeWidth="1.6" className="fill-none stroke-accent" />
      <Line x={126} y={55} width={46} tone="dark" thick={3} />
      <Line x={124} y={71} width={54} thick={3} />
      <Line x={124} y={79} width={40} thick={3} />
      <Line x={124} y={90} width={50} thick={3} />
      <path d="M96 61h26" strokeWidth="1.6" className="stroke-accent" />
      <Done x={102} y={110} />
    </Canvas>
  );
}
