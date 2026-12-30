// The moving light-blue background: three soft glows and three ribbons. Decoration only.
// Everything moves by `transform`, so the graphics chip does the work.
const RIBBONS = [
  { id: 'far', colors: ['rgba(116,190,241,.85)', 'rgba(214,238,253,.35)'], depth: 90 },
  { id: 'middle', colors: ['rgba(255,255,255,.85)', 'rgba(150,208,246,.55)'], depth: 70 },
  { id: 'near', colors: ['rgba(112,187,240,.9)', 'rgba(196,230,252,.5)'], depth: 110 },
] as const;

const TOP =
  'M0 100 C240 -20 480 -20 720 100 S1200 220 1440 100 S1920 -20 2160 100 S2640 220 2880 100';

/** The lower edge repeats after half the width, so the movement has no visible seam. */
function ribbon(depth: number): string {
  const y = (offset: number): string => String(depth + offset);
  return `${TOP} V${y(100)} C2640 ${y(240)} 2400 ${y(190)} 2160 ${y(80)} S1680 ${y(-10)} 1440 ${y(100)} S960 ${y(190)} 720 ${y(80)} S240 ${y(-10)} 0 ${y(100)} Z`;
}

export function Backdrop() {
  return (
    <div className="backdrop" aria-hidden="true">
      <div className="glow glow-left" />
      <div className="glow glow-top" />
      <div className="glow glow-right" />
      {RIBBONS.map(({ id, colors, depth }) => (
        <svg
          key={id}
          className={`ribbon ribbon-${id}`}
          viewBox="0 0 2880 360"
          preserveAspectRatio="none"
        >
          <defs>
            <linearGradient id={`ribbon-${id}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor={colors[0]} />
              <stop offset="1" stopColor={colors[1]} />
            </linearGradient>
          </defs>
          <path d={ribbon(depth)} fill={`url(#ribbon-${id})`} />
        </svg>
      ))}
    </div>
  );
}
