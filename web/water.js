// A tile of octave noise is shared by the GPU renderer and the canvas fallback.
// The display samples it at several moving, distorted coordinates.
(() => {
  const root=document.documentElement;
  const surface=document.getElementById('water');
  const media=matchMedia('(prefers-reduced-motion: reduce)');
  const still=()=>media.matches;
  const night=()=>root.dataset.palette==='night';
  let seed=23197;
  function random() {
    seed=(Math.imul(1664525,seed)+1013904223)>>>0;
    return seed/4294967296;
  }
  function texture() {
    const field=new Float32Array(512*512);
    for(let n=4,amp=.54; n<=256; n*=2,amp*=.52) {
      const lattice=Float32Array.from({length:n*n},random);
      for(let y=0;y<512;y++) {
        const fy=y*n/512, row=(fy|0)*n, next=(row+n)%(n*n);
        let v=fy%1; v=v*v*(3-2*v);
        for(let x=0;x<512;x++) {
          const fx=x*n/512, a=fx|0, b=(a+1)%n;
          let u=fx%1; u=u*u*(3-2*u);
          const top=lattice[row+a]*(1-u)+lattice[row+b]*u;
          const bottom=lattice[next+a]*(1-u)+lattice[next+b]*u;
          field[y*512+x]+=amp*((1-v)*top+v*bottom-.5);
        }
      }
    }
    return Uint8Array.from(field,z=>Math.max(0,Math.min(255,127.5+z*300)));
  }
  const noise=texture();

  function liquidGL(gl) {
    const program=gl.createProgram();
    function shader(type,source) {
      const s=gl.createShader(type);
      gl.shaderSource(s,source);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s,gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(program,s);
      gl.deleteShader(s);
    }
    shader(gl.VERTEX_SHADER,`
      attribute vec2 point;
      varying vec2 coord;
      void main() {
        coord=point*.5;
        gl_Position=vec4(point,0.,1.);
      }`);
    shader(gl.FRAGMENT_SHADER,`
      precision highp float;
      varying vec2 coord;
      uniform sampler2D field;
      uniform float time,aspect,night;
      float layer(vec2 p){ return texture2D(field,p).r-.5; }
      void main(){
        vec2 p=coord*vec2(aspect,1.);
        vec2 drift=vec2(sin(time*.84)*.09,time*.095);
        mat2 turn=mat2(.8,.6,-.6,.8);
        vec2 a=p*.61+vec2(.43,.66);
        float w=layer(a-drift);
        float v=layer(turn*a+drift*.73+.31);
        vec2 bend=vec2(w,v);
        vec2 q=turn*a*1.39+bend*.44-drift*.65;
        vec2 swirl=vec2(layer(q),layer(q.yx-.4+drift*.45));
        float ink=layer(a*1.75+swirl*.41+bend*.23-drift);
        float edge=layer(q*2.15+swirl*.6+.14);
        float light=.48+w*.67+v*.33+swirl.x*.77+ink*.84+edge*.16;
        float focus=smoothstep(.03,.53,length(coord*vec2(1.25,1.)));
        light+=.2*focus-.12;
        vec3 deep=mix(vec3(.022,.119,.26),vec3(.008,.02,.06),night);
        vec3 body=mix(vec3(.044,.443,.756),vec3(.035,.172,.378),night);
        vec3 sky=mix(vec3(.22,.81,1.),vec3(.135,.57,.88),night);
        vec3 color=mix(deep,body,smoothstep(.02,.57,light));
        color=mix(color,sky,smoothstep(.51,.91,light));
        color=mix(color,vec3(.76,.977,1.),smoothstep(.85,1.27,light)*.86);
        color*=.72+.28*focus;
        float grain=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711,.00584))))-.5;
        gl_FragColor=vec4(color+grain*.028,1.);
      }`);
    gl.linkProgram(program);
    if(!gl.getProgramParameter(program,gl.LINK_STATUS)) throw new Error('WebGL link failed');
    gl.useProgram(program);
    const pos=gl.getAttribLocation(program,'point');
    gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
    gl.enableVertexAttribArray(pos);
    gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);
    gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D,0,gl.LUMINANCE,512,512,0,gl.LUMINANCE,gl.UNSIGNED_BYTE,noise);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    const loc=name=>gl.getUniformLocation(program,name);
    const time=loc('time'),aspect=loc('aspect'),palette=loc('night');
    return t=>{
      gl.viewport(0,0,surface.width,surface.height);
      gl.uniform1f(time,t);
      gl.uniform1f(aspect,surface.width/surface.height);
      gl.uniform1f(palette,night()?1:0);
      gl.drawArrays(gl.TRIANGLES,0,3);
    };
  }

  function liquid2D(canvas) {
    const ctx=canvas.getContext('2d',{alpha:false});
    let frame;
    function sample(x,y) {
      const px=(x+40)*512,py=(y+40)*512;
      const a=px&511,b=(a+1)&511,c=(py&511)*512,d=(c+512)&262143;
      const u=px%1,v=py%1;
      return ((noise[c+a]*(1-u)+noise[c+b]*u)*(1-v)+(noise[d+a]*(1-u)+noise[d+b]*u)*v)/255-.5;
    }
    return t=>{
      const W=canvas.width,H=canvas.height, base=night()?0:1;
      if (!frame || frame.width!==W || frame.height!==H) frame=ctx.createImageData(W,H);
      const dx=Math.sin(t*.84)*.09,dy=t*.095;
      for(let y=0,i=0;y<H;y++) for(let x=0;x<W;x++,i+=4) {
        const a=(x-W*.5)/H*.61+.43,b=(.5*H-y)/H*.61+.66;
        const w=sample(a-dx,b-dy),v=sample(.8*a-.6*b+dx*.73+.31,.6*a+.8*b+dy*.73+.31);
        const q=(.8*a-.6*b)*1.39+w*.44-dx*.65,r=(.6*a+.8*b)*1.39+v*.44-dy*.65;
        const g=sample(q,r),h=sample(r-.4+dx*.45,q-.4+dy*.45);
        const z=sample(a*1.75+g*.41+w*.23-dx,b*1.75+h*.41+v*.23-dy);
        const l=Math.max(0,Math.min(1.25,.41+w*.67+v*.33+g*.77+z*.84));
        const shine=Math.max(0,l-.66), hot=Math.max(0,l-.94);
        frame.data[i]=4+l*12+shine*102+hot*250;
        frame.data[i+1]=10+base*22+l*(72+base*70)+shine*174;
        frame.data[i+2]=28+base*28+l*(138+base*88)+shine*132;
        frame.data[i+3]=255;
      }
      ctx.putImageData(frame,0,0);
    };
  }

  let bg=surface, gpu=false, render;
  function renderer(){
    try {
      const gl=bg.getContext('webgl',{alpha:false,antialias:false,powerPreference:'low-power'});
      if (gl) {render=liquidGL(gl);gpu=true;return;}
    } catch {
      bg=surface.cloneNode(false);
      surface.replaceWith(bg);
    }
    gpu=false;
    render=liquid2D(bg);
  }
  renderer();

  let last=0,raf=0;
  function tick(now) {
    if (now-last>(gpu?30:62)) {
      render(now*.001);
      last=now;
    }
    raf=requestAnimationFrame(tick);
  }
  function sync(){
    cancelAnimationFrame(raf);
    if(document.hidden) return;
    const scale=Math.min(1,(gpu?1550:475)/Math.max(innerWidth,innerHeight));
    bg.width=Math.max(1,Math.round(innerWidth*scale));
    bg.height=Math.max(1,Math.round(innerHeight*scale));
    render(still()?3.1:performance.now()*.001);
    if(!still()) raf=requestAnimationFrame(tick);
  }
  surface.addEventListener('webglcontextlost',event=>{event.preventDefault();cancelAnimationFrame(raf);});
  surface.addEventListener('webglcontextrestored',()=>{renderer();sync();});
  window.addEventListener('resize',sync);
  window.addEventListener('scenechange',sync);
  document.addEventListener('visibilitychange',sync);
  media.addEventListener('change',sync);
  sync();
})();
