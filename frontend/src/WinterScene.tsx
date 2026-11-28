import {useEffect,useRef} from "react";
export function WinterScene(){
 const scene=useRef<HTMLDivElement>(null);
 useEffect(()=>{const reduced=matchMedia("(prefers-reduced-motion:reduce)");let x=0,y=0,frame=0;
 const render=()=>{frame=0;scene.current?.style.setProperty("--x",x+"px");scene.current?.style.setProperty("--y",(y+Math.min(12,scrollY*.045))+"px")};
 const schedule=()=>{if(!frame&&!reduced.matches)frame=requestAnimationFrame(render)};
 const move=(e:PointerEvent)=>{x=((e.clientX-(innerWidth-Math.min(520,innerWidth))/2)/Math.min(520,innerWidth)-.5)*30;y=(e.clientY/innerHeight-.5)*24;schedule()};
 window.addEventListener("pointermove",move,{passive:true});window.addEventListener("scroll",schedule,{passive:true});return()=>{cancelAnimationFrame(frame);window.removeEventListener("pointermove",move);window.removeEventListener("scroll",schedule)}},[]);
 return <div ref={scene} className="winter-scene" aria-hidden="true"><div className="background-mountains"/><div className="background-fog"/><div className="foreground-trees"/><div className="snow-particles"/></div>
}
