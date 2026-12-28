import React from 'react';
import {Zine} from './zine';
import {Composition, registerRoot, useCurrentFrame, useVideoConfig} from 'remotion';

const clamp = x => Math.max(0, Math.min(1, x));
const ease = x => 1 - (1 - clamp(x)) ** 3;
const silk = x => (1 - Math.cos(clamp(x) * Math.PI)) / 2;
const sans = 'Noto Sans CJK SC, PingFang SC, Microsoft YaHei, sans-serif';
const serif = 'Noto Serif CJK SC, Songti SC, SimSun, serif';

// All animation is a function of the film frame, including after a cut or a seek.
function Card({card, frame, width, height, fps}) {
  const {kind, title, sub, label, accent, anchor, scale, count, theme} = card;
  const t = card.still ? 1.5 : frame / Math.min(fps * 1.32 / card.speed, count * 0.45);
  const out = silk((count - 1 - frame) / Math.min(fps * 0.6 / card.speed, count * 0.25));
  const f = frame / count;
  const draw = ease(t);
  const poetic = theme === 'poem';
  const font = card.font ? '"' + card.font + '", ' + sans : poetic ? serif : sans;
  const col = (anchor - 1) % 3;
  const size = Math.min(height / 1080, width / 1200) * scale;
  const centered = ['chapter','title','credits'].includes(kind);
  const w = Math.min(centered ? 1160 : 760, width * 0.82 / size);
  const x = [width * 0.09, width / 2 - w * size / 2, width * 0.91 - w * size][col];
  const top = Math.max(height * 0.18, height * 0.07 + 170 * size);
  const y = [height - Math.max(height * 0.25, top), height * 0.49, top][Math.floor((anchor-1)/3)];
  const ink = card.color;
  const ctx = document.createElement('canvas').getContext('2d');

  // Fit to actual local glyph widths. Only text nodes, never injected markup.
  function text(str, px, py, pt, opts = {}) {
    if (!str) return null;
    const {align = 'start', family = font, color = ink, weight = 400,
      spacing = 2, max = w, delay = 0, rise = 18} = opts;
    const a = ease((t - delay) * 1.35);
    ctx.font = weight + ' ' + pt + 'px ' + family;
    const length = ctx.measureText(str).width + Array.from(str).length * spacing;
    const fit = Math.min(1, max / Math.max(1, length));
    return <text x={px} y={py + (1-a) * rise} fill={color} textAnchor={align}
      fontSize={pt*fit} fontWeight={weight} fontFamily={family}
      letterSpacing={spacing*fit} opacity={a}>{str}</text>;
  }
  if (card.layout) return <Zine {...{card,width,height,font,sans,text,draw}}
    fade={card.still ? 1 : out*silk(t*2.6)} />;
  const micro = {family: sans, spacing: 5, weight: 500, color: accent};
  const center = {align: 'middle'};
  const small = {...center, family: sans, spacing: 6, delay: 0.38};
  const stroke = {fill:'none', stroke:accent, strokeWidth:2, strokeLinecap:'round'};
  const line = (x1, y1, x2, y2, p=draw) =>
    <line {...stroke} x1={x1} y1={y1} x2={x1+(x2-x1)*p} y2={y1+(y2-y1)*p}/>;
  const mid = w/2;
  // Small tide mark, expanding and contracting as the title breathes.
  const tide = <g transform={'translate('+mid+' -111)'}>
    <circle fill={accent} r={7*draw} cy={-12*draw}/>
    {[0,1,2].map(i => {
      const dy = 6 * Math.sin(f * 5 + i * 0.78);
      return <path key={i} {...stroke} strokeWidth={1.5} opacity={1-i*0.24}
        transform={'translate(0 '+i*6+') scale('+ease(t-i*0.07)+' 1)'}
        d={'M-54 0 Q-27 '+dy+' 0 0 T54 0'}/>;
    })}
  </g>;

  function artwork() {
    switch (kind) {
      case 'title':
        return <>
          {poetic ? tide : line(mid-105,-107,mid+105,-107)}
          {text(label,mid,-48,24,{...micro,...center,delay:0.08})}
          {text(title,mid,74,117,{...center,weight:poetic?400:700,
            spacing:poetic?18+22*(1-draw)+f*4:5, delay:0.12, rise:26})}
          {text(sub,mid,151,31,small)}
        </>;
      case 'chapter':
        return <>
          {text(label,mid,-74,35,{...micro,...center})}
          {line(mid,-37,mid-w*0.29,-37)}{line(mid,-37,mid+w*0.29,-37)}
          <g clipPath="url(#reveal)">
            {text(title,mid,58,86,{...center,spacing:12,delay:0.13})}
          </g>
          {text(sub,mid,134,33,small)}
        </>;
      case 'person':
        return <>
          {line(2,-88,2,95)}
          <g clipPath="url(#reveal)">
            {text(label,33,-70,24,{...micro,max:w-40})}
            {text(title,31,22,78,{delay:0.06,max:w-40,spacing:7})}
            {text(sub,33,89,35,{family:sans,delay:0.21,max:w-40,spacing:3})}
          </g>
        </>;
      case 'place':
        return <>
          <g transform="translate(38 -5)">
            <circle fill={accent} r={8*draw}/>
            {[0,1].map(i => {
              const r = (f*1.7 + i*0.5) % 1;
              return <circle key={i} {...stroke} r={10+32*r} opacity={1-r}/>;
            })}
          </g>
          {text(label,103,-60,24,{...micro,max:w-108})}
          {text(title,100,19,62,{max:w-108,delay:0.08})}
          {text(sub,103,83,32,{family:sans,delay:0.32,max:w-108})}
        </>;
      case 'stat': {
        const amount = ease(t-0.13);
        const textValue = (card.value*amount).toFixed(Number.isInteger(card.value)?0:1) + card.unit;
        return <>
          {text(label,0,-113,26,micro)}
          {text(textValue,0,13,118,{family:sans,weight:600,spacing:1})}
          {line(2,49,w*0.8,49,amount)}
          <circle fill={accent} cx={2+(w*0.8-2)*amount} cy={49} r={6}/>
          {text(title,0,108,41,{delay:0.21})}
          {text(sub,0,160,28,{family:sans,delay:0.34})}
        </>;
      }
      case 'credits':
        return <g transform={'translate(0 '+(12-24*f)+')'}>
          {text(label,mid,-110,26,{...micro,...center})}
          {text(title,mid,-13,66,{...center,spacing:7,delay:0.12})}
          {line(mid-40,30,mid+40,30)}
          {text(sub,mid,109,37,{...small,spacing:3})}
        </g>;
    }
  }
  return <svg width={width} height={height} viewBox={'0 0 '+width+' '+height}>
    <defs>
      <clipPath id="reveal"><rect x={0} y={-190} width={w*ease(t*1.35)} height={390}/></clipPath>
      <radialGradient id="shade"><stop stopColor="#09111a" stopOpacity=".47"/>
        <stop offset="1" stopColor="#09111a" stopOpacity="0"/></radialGradient>
    </defs>
    <g opacity={out*silk(t*2.6)} transform={'translate('+x+' '+y+') scale('+size+')'}>
      <ellipse fill="url(#shade)" cx={centered?mid:w*0.32} cy={0} rx={w*0.92} ry={400}/>
      <g style={{filter:'drop-shadow(0px 2px 5px rgba(4,9,15,0.62))'}}>
        {artwork()}
      </g>
    </g>
  </svg>;
}

function Track({cards}) {
  const frame = useCurrentFrame();
  const {fps,width,height} = useVideoConfig();
  const card = cards.find(c => frame >= c.start && frame < c.start+c.count);
  return card ? <Card {...{card,fps,width,height}} frame={frame-card.start}/> : null;
}
const Root = () => <Composition id="FilmCut" component={Track}
  calculateMetadata={({props}) => ({
    width: props.width, height: props.height, fps: props.fps, durationInFrames: props.frames
  })}/>;
registerRoot(Root);
