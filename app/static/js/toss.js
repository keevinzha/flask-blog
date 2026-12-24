// Orthographic renderer. Local x points right, y down and z toward the viewer.
const { sin, cos, PI, atan2, sqrt } = Math;
const turn = 2 * PI;
const dot = (a,b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
const cross = ([x,y,z],[a,b,c]) => [y*c-z*b, z*a-x*c, x*b-y*a];
const times = (a,k) => a.map(x => x*k);
const diff = (a,b) => a.map((x,i) => x-b[i]);
const unit = a => times(a, 1/Math.hypot(...a));
const center = points => [0,1,2].map(i => points.reduce((s,p) => s+p[i],0)/points.length);

function rotation([yaw,pitch,roll]) {
  const a = cos(yaw), b = sin(yaw), c = cos(pitch), d = sin(pitch);
  const e = cos(roll), f = sin(roll);
  return ([x,y,z]) => {
    const u = a*x + b*z, v = a*z - b*x;
    const w = c*y - d*v;
    return [e*u-f*w, f*u+e*w, d*y+c*v];
  };
}

function gradient(ctx, coords, colors) {
  const g = ctx.createLinearGradient(...coords);
  colors.forEach((color,i) => g.addColorStop(i/(colors.length-1),color));
  return g;
}

function polygon(ctx,points,fill,stroke,width=1) {
  ctx.beginPath();
  for (const [x,y] of points) ctx.lineTo(x,y);
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
  if (stroke) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = width;
    ctx.stroke();
  }
}

function circle(ctx,x,y,r,fill,stroke,width=1) {
  ctx.beginPath();
  ctx.arc(x,y,r,0,turn);
  ctx.fillStyle = fill;
  ctx.fill();
  if (stroke) {
    ctx.lineWidth = width;
    ctx.strokeStyle = stroke;
    ctx.stroke();
  }
}

function star(ctx,x,y,r,fill) {
  ctx.save();
  ctx.translate(x,y);
  ctx.scale(r*.78,r);
  ctx.fillStyle = fill;
  ctx.fill(new Path2D('M0 -1 Q.12 -.12 1 0 Q.12 .12 0 1 Q-.12 .12 -1 0 Q-.12 -.12 0 -1'));
  ctx.restore();
}

// Pre-render the relief at high resolution, then project it onto the cylinder.
function mint(back) {
  const texture = document.createElement('canvas');
  texture.width = texture.height = 660;
  const ctx = texture.getContext('2d');
  ctx.translate(330,330);
  ctx.scale(3,3);
  const rim = gradient(ctx,[-75,-85,70,78],['#fff8c0','#ffda67','#dc881c','#fff396','#c6740e','#ffe37e']);
  const gold = gradient(ctx,[-70,-72,64,86],['#ffce4d','#fff3a4','#ffdb66','#fcb63a','#ffd85b']);
  const bronze = '#ad570f';
  circle(ctx,0,0,102,rim,bronze,1.6);
  circle(ctx,0,0,98,gold,'#fff6b0',2);
  circle(ctx,0,0,95,rim,'#bd7319',1.5);
  for (let i=0;i<80;i++) {
    const x=90*cos(i*turn/80), y=90*sin(i*turn/80);
    circle(ctx,x,y+1,1.9,'#b66c10');
    circle(ctx,x,y-.6,1.8,'#fff19c');
  }
  circle(ctx,0,0,84,gold,'#fff2a8',2);
  circle(ctx,0,0,82,gold,'#d7921d',1.7);
  ctx.lineCap = ctx.lineJoin = 'round';
  function relief(path,fill,width) {
    for (const [dy,color] of [[2.8,'#fff3a1'],[0,bronze]]) {
      ctx.save();
      ctx.translate(0,dy);
      if (fill) {
        ctx.fillStyle = dy ? color : fill;
        ctx.fill(path);
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.stroke(path);
      ctx.restore();
    }
  }
  if (!back) {
    relief(new Path2D('M-47 -6 L-44 -42 Q-44 -46 -40 -43 L-15 -25 Q0 -31 15 -25 L40 -43 Q44 -46 44 -42 L47 -6 Q60 41 0 41 Q-60 41 -47 -6Z'),rim,5);
    relief(new Path2D('M-27 1 q7 10 14 0 M13 1 q7 10 14 0 M-6 16 q6 7 12 0 M-57 10 l16 3 M-56 26 l15 -4 M57 10 l-16 3 M56 26 l-15 -4'),null,5);
    for (const x of [-26,26]) circle(ctx,x,15,4,'#f29a35');
  } else {
    relief(new Path2D('M-36 18 C-25 4 -18 -9 0 -9 S25 4 36 18 C50 41 28 50 11 43 Q0 39 -11 43 C-28 50 -50 41 -36 18Z'),rim,4);
    for (const sign of [-1,1]) {
      for (const [x,y,r,angle] of [[16,-32,15,.18],[44,-12,13,.46]]) {
        const toe = new Path2D();
        toe.ellipse(sign*x,y,10,r,sign*angle,0,turn);
        relief(toe,rim,4);
      }
    }
  }
  for (const [x,y,r] of [[0,-61,9],[-19,-57,4],[19,-57,4],[-46,46,5],[46,46,5]]) star(ctx,x,y,r,bronze);
  ctx.fillStyle = bronze;
  ctx.font = 'bold 13px Georgia, serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  [...'MAOWO'].forEach((letter,i) => {
    ctx.save();
    ctx.rotate((2-i)*.215);
    ctx.fillText(letter,0,63);
    ctx.restore();
  });
  return texture;
}

const coins = [mint(false),mint(true)];
const ring = Array.from({length:144},(_,i) => [102*cos(i*turn/144),102*sin(i*turn/144),0]);

function coin(ctx,rotate) {
  const u = rotate([1,0,0]), v = rotate([0,1,0]), normal = rotate([0,0,1]);
  const back = normal[2]<0;
  const edge = times(normal,back ? -9 : 9);
  const points = ring.map(rotate);
  points.forEach((p,i) => {
    const q = points[(i+1)%points.length];
    if (p[2]+q[2] < -1e-5) return;
    const shade = 48 - (p[0]+p[1])*.14 + (i%2 ? 9 : -7);
    polygon(ctx,[diff(p,edge),diff(q,edge),diff(q,times(edge,-1)),diff(p,times(edge,-1))],
      'hsl(36 88% ' + shade + '%)', '#9c560e', .65);
  });
  ctx.save();
  const sign = back ? -1 : 1;
  ctx.transform(u[0],u[1],sign*v[0],sign*v[1],edge[0],edge[1]);
  ctx.drawImage(coins[+back],-110,-110,220,220);
  circle(ctx,0,0,101,'rgba(117,61,4,' + (.32*(1-Math.abs(normal[2]))) + ')');
  ctx.restore();
}

// Build the supporting planes of the regular solids once per option change.
function regular(n) {
  const points = [];
  const phi = (1+sqrt(5))/2;
  for (const x of [-1,1]) for (const y of [-1,1]) {
    if (n===4) points.push([x,y,x*y]);
    if (n===6) points.push([x,y,1],[x,y,-1]);
    if (n===20) points.push([0,x,y*phi],[y*phi,0,x],[x,y*phi,0]);
  }
  if (n===8) for (const s of [-1,1]) points.push([s,0,0],[0,s,0],[0,0,s]);
  const faces = new Map();
  for (let i=0;i<points.length;i++) for (let j=0;j<i;j++) for (let k=0;k<j;k++) {
    const a=points[i], b=points[j], c=points[k];
    let normal = unit(cross(diff(b,a),diff(c,a)));
    if (dot(normal,a)<0) normal = times(normal,-1);
    const distances = points.map(p => dot(normal,diff(p,a)));
    if (distances.some(d => d>1e-6)) continue;
    const face = points.filter((p,id) => Math.abs(distances[id])<1e-6);
    const key = face.join('/');
    if (faces.has(key)) continue;
    const u = unit(diff(a,center(face))), v = cross(normal,u);
    const angle = p => atan2(dot(v,p),dot(u,p));
    faces.set(key,face.sort((a,b) => angle(a)-angle(b)));
  }
  const radius = n===4 ? 126 : n===6 ? 116 : 118;
  return [...faces.values()].map(face => face.map(p => times(unit(p),radius)));
}

// Each pair of opposite cube faces carries the same number on a D3.
// D5 and D7 use a gem with decorative facets. The draw is per option,
// independent of how many facets carry a number.
const shapes = {3:6, 4:4, 5:20, 6:6, 7:20, 8:8};

function die(n) {
  const polygons = regular(shapes[n]);
  const faces = polygons.map(points => {
    const mid = center(points);
    const edge = diff(points[1],points[0]);
    let normal = unit(cross(edge,diff(points[2],points[0])));
    if (dot(normal,mid)<0) normal = times(normal,-1);
    let down = unit(diff(center(points.slice(0,2)),mid));
    if (points.length===4) {
      // Align the side numbers with the first face, including the top and bottom.
      const front = unit(center(polygons[0]));
      const vertical = unit(diff(center(polygons[0].slice(0,2)),center(polygons[0])));
      const pole = dot(normal,vertical);
      down = Math.abs(pole)>.5 ? times(front,-pole) : vertical;
    }
    const right = cross(down,normal);
    const yaw = -atan2(normal[0],normal[2]);
    const pitch = Math.asin(Math.max(-1,Math.min(1,normal[1])));
    const [x,y] = rotation([yaw,pitch,0])(right);
    const size = Math.min(78,Math.hypot(...edge)*(points.length===3 ? .46 : .62));
    return {points,mid,normal,right,down,size,angles:[yaw,pitch,-atan2(y,x)]};
  });

  // On D6 and D8 opposite faces add up to 7 and 9 respectively.
  let pair = 0;
  for (const face of faces) {
    if (face.number !== undefined) continue;
    pair++;
    if (n===4) {
      face.number = pair;
      continue;
    }
    const opposite = faces.find(f => dot(f.normal,face.normal)<-.99999);
    if (n===6 || n===8) {
      face.number = pair;
      opposite.number = n+1-pair;
    } else {
      face.number = opposite.number = pair<=n ? pair : 0;
    }
  }
  return faces;
}

function renderDie(ctx,faces,rotate,selected) {
  ctx.lineJoin = 'round';
  const cube = faces.length===6;
  if (cube) {
    // A round stroke around the projected inner cube forms the curved silhouette.
    const edge = gradient(ctx,[-60,-80,68,68],['#83d1ab','#317e69','#143a35','#082b27']);
    for (const face of faces) {
      if (rotate(face.normal)[2]>0) {
        polygon(ctx,face.points.map(p => times(rotate(p),.84)),edge,edge,22);
      }
    }
  }
  for (const face of faces) {
    const normal = rotate(face.normal);
    if (normal[2]<=0) continue;
    const points = face.points.map(rotate);
    const mid = rotate(face.mid);
    const active = face===selected;
    const light = 23 + 22 * dot(normal,[-.48,-.58,.66]);
    const tint = l => 'hsl(164 43% ' + l + '%)';
    const u = rotate(face.right), v = rotate(face.down);
    const bevel = gradient(ctx,[mid[0]-24,mid[1]-60,mid[0]+35,mid[1]+60],
      active ? ['#ffe798','#b17122','#fff1a6','#c7903c'] :
        [tint(light+22),tint(light+3),tint(light+12),tint(light-5)]);
    const enamel = gradient(ctx,[mid[0]-45,mid[1]-58,mid[0]+35,mid[1]+65],
      [tint(light+6),tint(light-4),tint(light-14)]);
    if (cube) {
      ctx.save();
      ctx.transform(u[0],u[1],v[0],v[1],mid[0],mid[1]);
      for (const [size,radius,fill] of [[59,12,bevel],[55,9,enamel]]) {
        ctx.beginPath();
        ctx.roundRect(-size,-size,2*size,2*size,radius);
        ctx.fillStyle = fill;
        ctx.fill();
      }
      ctx.restore();
    } else {
      const inset = points.map(p => diff(p,times(diff(p,mid),.075)));
      polygon(ctx,points,bevel,'#123f35',2.2);
      polygon(ctx,inset,enamel,active ? '#fff3ad' : '#dcf1ce80',1);
    }

    ctx.save();
    ctx.transform(u[0],u[1],v[0],v[1],mid[0],mid[1]);
    if (!face.number) {
      star(ctx,0,0,13,'#f9db8f');
      ctx.restore();
      continue;
    }
    ctx.fillStyle = '#fff3be';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = 'bold ' + face.size + 'px Georgia, serif';
    ctx.shadowColor = '#052f27';
    ctx.shadowOffsetY = 2;
    ctx.shadowBlur = 2;
    ctx.fillText(face.number,0,face.size*.03,Math.hypot(...diff(face.points[1],face.points[0]))*.78);
    ctx.shadowBlur = ctx.shadowOffsetY = 0;
    if (face.number===6) ctx.fillRect(-face.size*.17,face.size*.42,face.size*.34,2);
    ctx.restore();
  }
}

function backdrop(ctx,height,shift) {
  ctx.save();
  ctx.translate(270,135);
  ctx.scale(1,.62);
  const glow = ctx.createRadialGradient(0,0,30,0,0,210);
  glow.addColorStop(0,'#f6c76830');
  glow.addColorStop(1,'#f6c76800');
  ctx.fillStyle = glow;
  ctx.fillRect(-210,-210,420,420);
  ctx.restore();
  ctx.strokeStyle = '#c492405e';
  ctx.lineWidth = 1.15;
  ctx.beginPath();
  ctx.ellipse(270,137,193,51,-.23,0,turn);
  ctx.setLineDash([3,6]);
  ctx.stroke();
  ctx.setLineDash([]);
  for (const [x,y,s] of [[103,104,12],[128,85,5],[406,56,14],[444,163,6],[139,204,9],[383,214,9]]) {
    star(ctx,x,y,s,'#d9a345');
  }
  for (const [x,y] of [[86,153],[419,119],[369,31],[184,229],[441,196],[159,43]]) {
    circle(ctx,x,y,2.6,'#ebc377');
  }
  ctx.save();
  ctx.translate(270+shift,249);
  ctx.scale(1+height*.45,.12+height*.06);
  const shadow = ctx.createRadialGradient(0,0,0,0,0,97);
  shadow.addColorStop(0,'rgba(90,62,27,'+(.27-.2*height)+')');
  shadow.addColorStop(1,'#5b3e1b00');
  circle(ctx,0,0,97,shadow);
  ctx.restore();
}

const wrap = a => atan2(sin(a),cos(a));
const smooth = t => t*t*(3-2*t);

// Slow-motion flight followed by shorter ballistic arcs. With constant gravity,
// a bounce retaining 27% of the vertical velocity reaches 7% of the height.
const restitution = .27;
function flight(t) {
  let duration = 1-restitution;
  let speed = 1;
  while (t>=duration && speed>.01) {
    t -= duration;
    duration *= restitution;
    speed *= restitution;
  }
  if (speed<=.01) return {height:0,rock:0};
  const f = t/duration;
  return {height:4*f*(1-f)*speed*speed,rock:sin(turn*f)*speed};
}

export class Toss {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.ctx.scale(canvas.width/540,canvas.height/272);
  }

  reset(n) {
    this.faces = n===2 ? null : die(n);
    const angles = {
      2:[-.34,.28,-.13], 4:[-.73,-.17,.16], 6:[-.51,-.46,-.06],
      8:[-.21,.27,-.04], 20:[-.08,-.10,-.03],
    };
    this.camera = rotation(angles[shapes[n] || n]);
    this.selected = this.faces?.[0];
    this.angles = this.selected?.angles || [0,0,0];
    this.render(this.angles);
  }

  render(angles,height=0,shift=0,spin=0,wobble=0) {
    const ctx = this.ctx;
    ctx.clearRect(0,0,540,272);
    backdrop(ctx,height,shift);
    ctx.save();
    ctx.translate(270+shift,132-38*height);
    const scale = (this.faces ? .94 : 1) * (1-.23*height);
    ctx.scale(scale,scale);
    const base = rotation(angles);
    const airborne = rotation([spin*(this.faces ? .5 : 0),spin,wobble]);
    const rotate = p => this.camera(airborne(base(p)));
    if (this.faces) renderDie(ctx,this.faces,rotate,this.selected);
    else coin(ctx,rotate);
    ctx.restore();
  }

  play(index,reduced) {
    const matches = this.faces?.filter(f => f.number===index+1);
    const landing = matches && matches[Math.floor(Math.random()*matches.length)];
    const target = landing?.angles || [0,index*PI,0];
    const delta = target.map((a,i) => wrap(a-this.angles[i]));
    const start = performance.now();
    const direction = Math.random()<.5 ? -1 : 1;
    const turns = this.faces ? 4 : 6;
    const duration = 5500;
    return new Promise(resolve => {
      let frame, timer;
      const finish = () => {
        cancelAnimationFrame(frame);
        clearTimeout(timer);
        this.selected = landing;
        this.angles = target;
        this.render(target);
        this.skip = null;
        resolve();
      };
      this.skip = finish;
      if (reduced) {
        this.render(this.angles);
        timer = setTimeout(finish,duration+500);
        return;
      }
      const tick = now => {
        const t = Math.max(0,(now-start)/duration);
        this.selected = t>.88 ? landing : null;
        if (t>=1) {
          this.render(target);
          timer = setTimeout(finish,500);
          return;
        }
        const {height,rock} = flight(t);
        const u = Math.min(t/(1-restitution),1);
        const angles = this.angles.map((a,i) => a+delta[i]*smooth(u));
        const spin = u<1 ? turns*turn*(u*.92+.08*u*u) : turns*turn+rock*2.3;
        const drift = direction*(52*sin(turn*u)*height+rock*15);
        this.render(angles,height,drift,spin,direction*(.56*sin(PI*u)+.36*rock));
        frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    });
  }
}
