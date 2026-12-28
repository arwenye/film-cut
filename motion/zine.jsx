import React from 'react';

// This is a paper matte. Only FFmpeg sees the photograph or the moving plate.
export function Zine({card, width: w, height: h, font, sans, text, draw, fade}) {
  const {layout, window: [x, y, a, b], accent, color: ink, label, title, sub, scale} = card;
  const wide = w > h;
  const u = Math.min(w, h) / 1000;
  const tx = wide ? w * .663 : w * .097;
  const rows = {minimal:.54, line:.735, travel:.47, stamp:.61, abstract:.66, tear:.65};
  const ty = h * (wide ? rows[layout] : layout === 'minimal' ? .76 : .826);
  const max = w * (wide ? .285 : ['stamp','abstract','travel'].includes(layout) ? .55 : .808);
  const light = '#F4F0E5';
  const stroke = {stroke: ink, strokeWidth: 1.6 * u, fill: 'none'};
  const amplitude = Math.min(a, b) * .082;
  const edge = Array.from({length: 161}, (_, i) => {
    const k = i / 160;
    const d = amplitude * (.54 + .21*Math.sin(13*k) + .12*Math.sin(39*k)
      + .06*Math.sin(97*k) + .06*Math.sin(17*i));
    return wide ? [x+a-d, y+b*k] : [x+a*k, y+b-d];
  });
  const corner = wide ? [x, y+b] : [x+a, y];
  const aperture = layout === 'tear'
    ? 'M'+x+' '+y+' L'+edge.join(' L')+' L'+corner+' Z'
    : 'M'+x+' '+y+' h'+a+' v'+b+' h'+(-a)+' Z';
  // Keep the fibres fixed to the paper. Random noise per frame would shimmer.
  const paper = <pattern id="grain" width={64*u} height={64*u} patternUnits="userSpaceOnUse">
    {Array.from({length: 88}, (_, i) => <path key={i} stroke={ink}
      strokeWidth={u*.85} opacity={.045 + .02*Math.cos(i)}
      d={'M'+(32+31*Math.sin(i*63))*u+' '+(32+31*Math.cos(i*27))*u+' l'+(2+i%4)*u+' '+u}/>)}
  </pattern>;
  const footer = {family: sans, max, spacing: 2.8*u, rise: 5*u};
  const line = (x1, y1, x2, y2) => <line {...stroke} x1={x1} y1={y1}
    x2={x1+(x2-x1)*draw} y2={y1+(y2-y1)*draw}/>;

  function marks() {
    switch (layout) {
      case 'minimal':
        return <circle fill={accent} cx={x+a+28*u} cy={y-21*u} r={20*u*draw}/>;
      case 'line':
        return <>
          {line(x*.36, y+b*.72, x, y+b*.55)}
          {line(x+a, y+b*.55, w*.951, y+b*.17)}
          <circle fill={accent} cx={w*.951} cy={y+b*.17} r={27*u*draw}/>
          {line(x+a*.67, y+b, x+a*.53, y+b+56*u)}
        </>;
      case 'travel':
        return <>
          <rect {...stroke} x={x-8*u} y={y-8*u} width={a+16*u} height={b+16*u}/>
          <path {...stroke} strokeDasharray={5*u+' '+9*u}
            d={wide ? 'M'+w*.629+' 0V'+h : 'M0 '+h*.642+'H'+w}/>
          {wide && [165,230,295].map(d => <path key={d} {...stroke} opacity=".35"
            d={'M'+tx+' '+(ty+d*u)+'h'+max*.58}/>)}
          <g transform={'translate('+(w*.89-18*u)+' '+(ty+(wide?213:0)*u)+') scale('+u*draw+') rotate(-14)'}>
            <circle r="55" stroke={accent} strokeWidth="3" fill="none"/>
            <circle r="43" stroke={accent} strokeDasharray="2 4" strokeWidth="4" fill="none"/>
            <path fill={accent} d="M-30 6L32-20L7 25L-2 6L15-9L-7 4Z"/>
          </g>
        </>;
      case 'stamp': {
        const k = wide ? 1 : .86;
        return <g transform={'translate('+(wide ? tx+max-62*u : w*.834)+' '+(ty-(wide?272:35)*u)+') scale('+k*u*draw+') rotate(-5)'}>
          <rect x="-59" y="-59" width="118" height="118" rx="7" fill={accent}/>
          <rect x="-51" y="-51" width="102" height="102" rx="3" stroke={light} strokeWidth="2" fill="none"/>
          <text textAnchor="middle" fontFamily={font} fontSize="80" y="28" fill={light}>{Array.from(title)[0]}</text>
        </g>;
      }
      case 'abstract':
        return <g transform={'translate('+(wide ? tx : w*.704)+' '+(ty-(wide?230:4)*u)+') scale('+(wide?draw:draw*.4)+' 1)'}>
          <rect width={max} height={74*u} y={-74*u} fill={ink}/>
          <circle cx={max*.68} cy={-69*u} r={47*u} fill={accent}/>
          <path d={'M0 0Q'+max*.22+' '+(-85*u)+' '+max*.5+' '+(-29*u)+'T'+max+' '+(-55*u)+'V0Z'} fill={light}/>
          {line(0,10*u,max,10*u)}
        </g>;
      case 'tear':
        return <>
          <polyline points={edge.join(' ')} stroke="#FFFEF8" fill="none" strokeWidth={6*u}/>
          <circle cx={wide ? x+a+51*u : x+a*.84} cy={wide ? y+b*.23 : y+b+8*u}
            r={(wide?81:48)*u*draw} fill={accent}/>
        </>;
    }
  }

  const vertical = wide && layout === 'stamp' && /^[\u3400-\u9fff]{2,6}$/u.test(title);
  const lettering = vertical ? Array.from(title).map((glyph, i, all) =>
    <g key={i}>{text(glyph, tx, h*.47+(i-(all.length-1)*.5)*102*u, 80*u*scale,
      {max, spacing:0, rise:12*u, delay:i*.05})}</g>) : <>
      {text(label, tx, ty-99*u, 22*u*scale, {...footer, color:accent, weight:600, spacing:4*u})}
      {text(title, tx-4*u, ty, 80*u*scale, {max, spacing:7*u, rise:16*u, delay:.1})}
      {text(sub, tx, ty+64*u, 26*u*scale, {...footer, delay:.22})}
    </>;
  return <svg width={w} height={h} viewBox={'0 0 '+w+' '+h}>
    <defs>{paper}</defs>
    <g opacity={fade}>
      {[light, 'url(#grain)'].map(fill => <path key={fill} fill={fill} fillRule="evenodd"
        d={'M0 0H'+w+'V'+h+'H0Z '+aperture}/>)}
      {marks()}
      {lettering}
      {vertical && text(label, tx, h*.117, 22*u*scale, {...footer, color:accent})}
      {vertical && text(sub, tx, h*.877, 26*u*scale, footer)}
    </g>
  </svg>;
}
