import { useId } from "react";

// A deterministic, locally drawn landscape. The wide crop keeps the sun clear of the title.
function random(seed:number) {
  const n=Math.sin(seed*143.7)*25794.71;
  return n-Math.floor(n);
}
function ridge(points:number[][],seed:number) {
  const path:string[]=[];
  for(let j=1;j<points.length;j++){
    const [x,y]=points[j-1], [end,z]=points[j];
    for(let i=x;i<end;i+=3) {
      const noise = 5*Math.sin(i*.064+seed)+3*Math.cos(i*.175)+random(i+seed)*5;
      path.push(i+","+Math.round(y+(z-y)*(i-x)/(end-x)+noise));
    }
  }
  return "M"+path.join(" ")+" 1202,620 -5,620Z";
}

export function Summit({wide=false}:{wide?:boolean}){
  const id=useId().replace(/:/g,"");
  const paint=(key:string)=>"url(#"+id+key+")";
  const ref=(key:string)=>"#"+id+key;
  const shore=(x:number,layer:number)=>{
    const points=layer?[[0,415],[300,505],[450,534],[575,570],[698,606],[974,581],[1053,542],[1200,480]]:[[0,340],[293,437],[492,482],[619,498],[749,520],[949,494],[1022,452],[1200,414]];
    const j=Math.max(points.findLastIndex(([v])=>x>=v),0);
    const [a,b]=points[j], [c,d]=points[j+1]||[a+1,b];
    return b+(x-a)*(d-b)/(c-a);
  };
  return <svg className="summit" aria-hidden="true" viewBox={wide?"0 160 1200 430":"330 0 900 800"} preserveAspectRatio="xMidYMid slice">
    <defs>
      <linearGradient id={id+"sky"} x2="0" y2="1">
        <stop stopColor="#111633"/><stop offset=".24" stopColor="#353373"/>
        <stop offset=".52" stopColor="#9561a2"/><stop offset=".76" stopColor="#ed827c"/>
        <stop offset="1" stopColor="#ffce86"/>
      </linearGradient>
      <linearGradient id={id+"water"} x2="0" y2="1">
        <stop stopColor="#f39b82"/><stop offset=".22" stopColor="#97579b"/><stop offset=".55" stopColor="#52457f"/><stop offset="1" stopColor="#161c40"/>
      </linearGradient>
      <linearGradient id={id+"sun"} x2="0" y2="1"><stop stopColor="#fffbc3"/><stop offset="1" stopColor="#ffad58"/></linearGradient>
      <radialGradient id={id+"glow"}><stop stopColor="#ffbd5c" stopOpacity=".94"/><stop offset="1" stopColor="#ff9661" stopOpacity="0"/></radialGradient>
      <linearGradient id={id+"shade"}><stop stopColor="#1b1b39"/><stop offset=".26" stopColor="#201e41" stopOpacity=".93"/><stop offset=".67" stopColor="#31205d" stopOpacity="0"/></linearGradient>
      <path id={id+"fir"} d="M0 0l-5 22 3-2-8 16 5-2-8 15 7-3-10 18 10-4-13 22 16-6-1 24h8L3 76l15 5-10-20 8 3L6 46l7 4-8-17 5 3-8-17 3 3Z"/>
    </defs>
    <path fill={paint("sky")} d="M0 0h1200v480H0z"/>
    {Array.from({length:185},(_,i)=><circle key={i} cx={random(i)*1200} cy={random(i+333)*308} r={.5+random(i+7)*1.6} fill="#ffeac8" opacity={random(i+316)*.8}/>)}
    <path fill="#ffe9ce" d="M588 266l116-53-112 56zm282-91 58-27-56 29z" opacity=".72"/>
    <circle cx="889" cy="350" r="228" fill={paint("glow")}/>
    <circle cx="889" cy="350" r="75" fill={paint("sun")}/>
    <g fill="#ffdda1" opacity=".4">
      <path d="M425 335l168-10 34 4 113 2-137 4zm480 17 164-9 68 7zm-184 23 97-9 132 6z"/>
    </g>
    <path d={ridge([[0,300],[390,365],[610,310],[670,361],[709,345],[862,409],[980,361],[1110,304],[1200,355]],20)} fill="#a05480"/>
    <path d={ridge([[0,298],[300,342],[477,257],[607,350],[664,331],[788,415],[855,430],[1010,385],[1135,318],[1200,353]],32)} fill="#69447e"/>
    <path d={ridge([[0,375],[178,277],[419,368],[535,319],[740,433],[872,457],[998,414],[1040,381],[1200,314]],92)} fill="#46366d"/>
    <path d="M0 461h1200v350H0z" fill={paint("water")}/>
    {Array.from({length:120},(_,i)=>{
      const y=462+i*1.46;
      const x=889+Math.sin(i*.4)*5-i*.35;
      return <rect key={i} x={x-random(i)*105} y={y} width={18+random(i+44)*100} height={1+random(i+17)*2} rx="2" opacity={.9-i*.007} fill="#ffda89"/>;
    })}
    {Array.from({length:85},(_,i)=><path key={i} d={"M"+(random(i)*1200)+" "+(464+random(i+85)*270)+"h"+(random(120+i)*110)} stroke="#dfb4d8" opacity=".33" strokeWidth="2"/>)}
    <path d="M0 290L423 361 571 413 720 479 0 491ZM1200 372L1025 446 948 472 1200 485Z" fill="#292556"/>
    {[0,1].map(layer=><g key={layer} fill={layer?"#0e142e":"#1d2046"}>
      {Array.from({length:220},(_,i)=>{
        const x=i*5.6, y=shore(x,layer);
        if(x>650-layer*60&&x<997+layer*42)return null;
        const size=(.06+random(i+layer*470)*.57)*(1+layer*.6)*(x>1020?1.6:1);
        return <use key={i} href={ref("fir")} transform={"translate("+x+" "+(y-65*size)+") scale("+size+")"}/>;
      })}
      <path d={layer?"M0 415L300 505 450 534 575 570 698 606 445 662 0 700ZM1200 480L1053 542 974 581 1200 632Z":"M0 340L293 437 492 482 619 498 749 520 442 549 0 554ZM1200 414L1022 452 949 494 1200 510Z"}/>
    </g>)}
    <path fill="#0b1026" d="M0 530L320 592 499 650 605 666 680 708 790 720 961 659 1020 626 1200 561V810H0Z"/>
    <g fill="#0b1026">{[312,377,435,484,993,1051,1110,1195].map((x,i)=>
      <use key={x} href={ref("fir")} transform={"translate("+x+" "+(i<4?365+i*55:522-(i-4)*70)+") scale("+(i<4?2.9-i*.43:1.8+(i-4)*.53)+")"}/>)}</g>
    {wide&&<path fill={paint("shade")} d="M0 0h1200v800H0z"/>}
  </svg>;
}
