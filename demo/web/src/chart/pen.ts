import type { Theme } from './theme';

export interface TextLook {
  color: string;
  align?: 'left' | 'center' | 'right';
  weight?: 400 | 500 | 600 | 700;
  size?: number;
  /** 봉 위에 적을 때 배경색으로 둘러 읽기 쉽게 한다 */
  halo?: boolean;
}

/** 캔버스에 선과 글자를 또렷하게 그리는 도구. 좌표는 모두 CSS px 다. */
export class Pen {
  /** 가장 가는 선의 두께. 기기 픽셀의 정수 배라서 번지지 않는다 */
  readonly hair: number;

  constructor(
    readonly ctx: CanvasRenderingContext2D,
    readonly dpr: number,
    readonly theme: Theme,
    readonly size: number,
  ) {
    this.hair = Math.max(1, Math.floor(dpr)) / dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.lineJoin = 'round';
    ctx.lineCap = 'butt';
    ctx.textBaseline = 'alphabetic';
  }

  /** 기기 픽셀에 맞춘 좌표. 어긋나면 1px 선이 두 줄로 번진다. */
  snap(v: number) {
    return Math.round(v * this.dpr) / this.dpr;
  }

  horizontal(y: number, x0: number, x1: number, color: string, dash: number[] = [], width = this.hair) {
    this.line(x0, this.snap(y) + this.hair / 2, x1, this.snap(y) + this.hair / 2, color, dash, width);
  }

  vertical(x: number, y0: number, y1: number, color: string, dash: number[] = [], width = this.hair) {
    this.line(this.snap(x) + this.hair / 2, y0, this.snap(x) + this.hair / 2, y1, color, dash, width);
  }

  line(x0: number, y0: number, x1: number, y1: number, color: string, dash: number[] = [], width = 1.5) {
    const { ctx } = this;
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.setLineDash(dash);
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  /** 0~1 의 옅기로 칠한 네모 */
  fill(x: number, y: number, w: number, h: number, color: string, alpha = 1) {
    const { ctx } = this;
    const before = ctx.globalAlpha;
    ctx.globalAlpha = before * alpha;
    ctx.fillStyle = color;
    ctx.fillRect(this.snap(x), this.snap(y), this.snap(x + w) - this.snap(x), this.snap(y + h) - this.snap(y));
    ctx.globalAlpha = before;
  }

  round(x: number, y: number, w: number, h: number, r: number, fill: string, border?: string) {
    const { ctx } = this;
    ctx.beginPath();
    ctx.roundRect(this.snap(x), this.snap(y), w, h, r);
    ctx.fillStyle = fill;
    ctx.fill();
    if (border) {
      ctx.strokeStyle = border;
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  }

  dot(x: number, y: number, r: number, fill: string, border: string, width = 2) {
    const { ctx } = this;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = fill;
    ctx.strokeStyle = border;
    ctx.lineWidth = width;
    ctx.stroke();
    ctx.fill();
  }

  private font({ weight = 500, size = this.size }: Pick<TextLook, 'weight' | 'size'>) {
    this.ctx.font = `${weight} ${size}px ${this.theme.font}`;
  }

  measure(text: string, look: Pick<TextLook, 'weight' | 'size'> = {}) {
    this.font(look);
    return this.ctx.measureText(text).width;
  }

  /** y 는 글자의 가운데 높이다. */
  text(text: string, x: number, y: number, look: TextLook) {
    const { ctx } = this;
    this.font(look);
    ctx.textAlign = look.align ?? 'left';
    const base = y + (look.size ?? this.size) * 0.36; // 숫자와 한글의 눈에 보이는 가운데
    if (look.halo) {
      ctx.strokeStyle = this.theme.bg;
      ctx.lineWidth = 3;
      ctx.strokeText(text, x, base);
    }
    ctx.fillStyle = look.color;
    ctx.fillText(text, x, base);
  }
}
