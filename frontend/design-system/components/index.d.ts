/**
 * window.Miasma: Miasma's design system drawn the way the Presto draws it. No React: every component is a plain
 * function of (display, pens, ...) that draws into a Display, the same calls its MicroPython recipe makes.
 */

/** An RGB565-quantised colour, [red, green, blue], as display.create_pen() returns on the Presto. */
export type Pen = [number, number, number];

/** One pen per colour token, named with underscores for hyphens, as miasma_theme.Pens names them. */
export interface Pens {
  surface: Pen; surface_well: Pen; surface_tile: Pen; surface_pressed: Pen; line: Pen; line_strong: Pen;
  ink: Pen; ink_muted: Pen; ink_faint: Pen;
  lime: Pen; on_lime: Pen; lime_ink: Pen; lime_wash: Pen;
  ok: Pen; on_ok: Pen; ok_ink: Pen; warn: Pen; on_warn: Pen; warn_ink: Pen; warn_wash: Pen;
  fail: Pen; on_fail: Pen; fail_ink: Pen; pending: Pen; on_pending: Pen;
  [verdictOrSeries: string]: Pen;
}

/** A 480 by 480 RGB565 buffer on a canvas, with the PicoGraphics calls Miasma uses. */
export declare class Display {
  constructor(canvas: HTMLCanvasElement, width?: number, height?: number);
  createPen(red: number, green: number, blue: number): Pen;
  setPen(pen: Pen): void;
  setFont(name: "bitmap6" | "bitmap8"): void;
  setClip(x: number, y: number, width: number, height: number): void;
  removeClip(): void;
  clear(): void;
  pixel(x: number, y: number): void;
  rectangle(x: number, y: number, width: number, height: number): void;
  circle(x: number, y: number, radius: number): void;
  line(x1: number, y1: number, x2: number, y2: number): void;
  text(text: string, x: number, y: number, wrap?: number, scale?: number): void;
  measureText(text: string, scale?: number): number;
  update(): void;
}

export type Status = "ok" | "warn" | "fail" | "pending";
export type VerdictLevel = "fresh" | "fair" | "stale" | "poor" | "foul";
export type Quantity = "temperature" | "humidity" | "pressure" | "co2" | "particles" | "gas" | "light" | "lightning";
export type ReadoutStatus = "live" | "starting" | "waiting" | "failed";

export interface StatusBadgeProps { label: string; status: Status; width?: number }
export interface SensorCheckRowProps { rowIndex: number; name: string; label: string; status: Status }
export interface ReadoutRowProps { name: string; status: ReadoutStatus; lines: string[] }
export interface ScreenHeaderProps { title: string; aside?: string; icon?: Quantity; iconPen?: string; pages?: number; page?: number; top?: number }
export interface PawDotsProps { rightX: number; centreY: number; pages: number; current: number }
export interface VerdictCardProps { level: VerdictLevel; reason: string; advice?: string }
export interface VerdictScaleProps { level: VerdictLevel; width: number }
export interface MetricTileProps { quantity: Quantity; label: string; value: string; unit: string; trend?: "up" | "down" | "flat"; stale?: boolean; pressed?: boolean }
export interface MoodCatProps { mood: VerdictLevel | "asleep" | "alert"; scale: 2 | 5 }
export interface HistoryChartProps { quantity: Quantity; samples: (number | null)[]; minimum: number; maximum: number; gridlines?: number[]; startLabel: string; endLabel: string }
export interface QuantityPickerProps { quantities: Quantity[]; selected: number }
export interface SegmentedControlProps { labels: string[]; selected: number; pressed?: number }
export interface ButtonProps { label: string; variant: "primary" | "secondary"; pressed?: boolean }
export interface NoticeProps { text: string; tone?: "warn" | "info"; icon?: string; iconPen?: string }
export interface SettlingMeterProps { secondsLeft: number; secondsTotal: number }

export interface Miasma {
  version: string;
  screen: 480;
  margin: 24;
  Display: typeof Display;
  /** The colour a hex value becomes in the Presto's RGB565 framebuffer. */
  quantise(hex: string): string;
  /** Pens for the theme the page shows now, read from tokens.css. */
  pens(element?: Element): Pens;
  drawIcon(display: Display, name: string, x: number, y: number, scale?: number): void;
  iconSize(name: string, scale?: number): [number, number];
  iconNames: string[];
  roundedRectangle(display: Display, x: number, y: number, width: number, height: number, radius: number): void;
  statusBadge(display: Display, pens: Pens, x: number, y: number, label: string, status: Status, width?: number): number;
  badgeWidth(display: Display): number;
  checkRow(display: Display, pens: Pens, rowIndex: number, name: string, label: string, status: Status): void;
  readoutLayout(display: Display, rows: ReadoutRowProps[]): { valueX: number; tops: number[]; heights: number[] };
  readoutRow(display: Display, pens: Pens, layout: ReturnType<Miasma["readoutLayout"]>, index: number, row: ReadoutRowProps): void;
  screenHeader(display: Display, pens: Pens, props: ScreenHeaderProps): void;
  pawDots(display: Display, pens: Pens, rightX: number, centreY: number, pages: number, current: number): number;
  verdictScale(display: Display, pens: Pens, x: number, y: number, width: number, level: VerdictLevel): number;
  verdictCard(display: Display, pens: Pens, x: number, y: number, width: number, height: number, props: VerdictCardProps): void;
  metricTile(display: Display, pens: Pens, x: number, y: number, width: number, height: number, props: MetricTileProps): void;
  segmentedControl(display: Display, pens: Pens, x: number, y: number, width: number, height: number, labels: string[], selected: number, pressed?: number): void;
  button(display: Display, pens: Pens, x: number, y: number, label: string, variant: "primary" | "secondary", pressed?: boolean): number;
  notice(display: Display, pens: Pens, x: number, y: number, width: number, props: NoticeProps): number;
  settlingMeter(display: Display, pens: Pens, x: number, y: number, width: number, secondsLeft: number, secondsTotal: number): void;
  historyChart(display: Display, pens: Pens, x: number, y: number, width: number, height: number, props: HistoryChartProps): void;
  quantityPicker(display: Display, pens: Pens, x: number, y: number, width: number, quantities: Quantity[], selected: number): void;
  screens: Record<"sensorCheck" | "liveReadout" | "home" | "history", (display: Display, pens: Pens, options?: object) => void>;
  /** Draw at device resolution into a canvas, and redraw when the page's theme changes. */
  mount(target: string | HTMLCanvasElement, draw: (display: Display, pens: Pens) => void, options?: { width?: number; height?: number; zoom?: number }): () => void;
}

declare global { interface Window { Miasma: Miasma } }
