'use client';
import { useEffect, useRef } from 'react';

/** Perspective projection of a continuous, rotating stack of open metal frames. */
export function Passage() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const el = canvas.current;
    const ctx = el?.getContext('2d');
    if (!el || !ctx) return;
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    let frame = 0, visible = true;
    function draw() {
      if (!el || !ctx) return;
      const w = el.clientWidth, h = el.clientHeight;
      const dpr = Math.min(devicePixelRatio, 1.5);
      if (el.width !== Math.round(w*dpr) || el.height !== Math.round(h*dpr)) {
        el.width = Math.round(w*dpr); el.height = Math.round(h*dpr);
      }
      ctx.setTransform(dpr,0,0,dpr,0,0);
      ctx.fillStyle = '#0c0c0b'; ctx.fillRect(0,0,w,h);
      const track = el.closest<HTMLElement>('.passage-track');
      const travel = (track?.offsetHeight ?? h) - h;
      const p = motion.matches ? 0 : Math.max(0,Math.min(1,scrollY / Math.max(1,travel)));
      if(track) track.dataset.step = p < .18 ? 'intro' : String(Math.min(4,1+Math.floor((p-.18)/.205)));
      const cx=w*(w<650?.50:.54), cy=h*.46;
      for (let n=76;n>=1;n--) {
        const z=n+2-p*1.8;
        const r=Math.max(w,h)*3.4/z;
        const a=-.48 + n*.019 + p*.36;
        ctx.save(); ctx.translate(cx+r*.07,cy); ctx.rotate(a);
        ctx.beginPath(); ctx.roundRect(-r*.67,-r,r*1.34,r*2,r*.16);
        const shine=ctx.createLinearGradient(-r,-r,r,r);
        shine.addColorStop(0,'#272725'); shine.addColorStop(.24,'#aba9a2');
        shine.addColorStop(.32,'#484845'); shine.addColorStop(.54,'#141413');
        shine.addColorStop(.78,'#686862'); shine.addColorStop(1,'#1a1a18');
        ctx.strokeStyle=shine; ctx.lineWidth=r*.095; ctx.stroke();
        ctx.strokeStyle='rgba(240,239,230,.22)';ctx.lineWidth=Math.max(.45,r*.003);ctx.stroke();
        ctx.restore();
      }
    }
    function update(){cancelAnimationFrame(frame);if(visible)frame=requestAnimationFrame(draw);}
    const size=new ResizeObserver(update);size.observe(el);
    const intersection=new IntersectionObserver(([e])=>{visible=e.isIntersecting;update();});intersection.observe(el);
    window.addEventListener('scroll',update,{passive:true});motion.addEventListener('change',update);update();
    return ()=>{size.disconnect();intersection.disconnect();window.removeEventListener('scroll',update);motion.removeEventListener('change',update);cancelAnimationFrame(frame);};
  },[]);
  return <canvas ref={canvas} className="passage" aria-hidden="true"/>;
}
