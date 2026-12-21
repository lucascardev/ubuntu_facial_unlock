const button = document.querySelector('.code button');
const code = document.querySelector('.code code');
button.hidden = false;
button.setAttribute('aria-live', 'polite');
button.onclick = async () => {
  try {
    await navigator.clipboard.writeText(code.textContent);
    button.textContent = 'Copiado!';
  } catch {
    const range = document.createRange();
    range.selectNodeContents(code);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    button.textContent = 'Copie a seleção';
  }
  setTimeout(() => button.textContent = 'Copiar', 2500);
};

// Original point-cloud illustration. No camera or biometric data is used.
const ctx = document.querySelector('canvas').getContext('2d');
const {sqrt, sin, cos, exp, abs} = Math;
const bump = (v, w) => exp(-((v / w) ** 2));
const points = [];
for (let j = -76; j <= 76; j++) {
  const y = j / 77;
  const radius = sqrt(1 - y * y);
  for (let i = -66; i <= 66; i++) {
    const u = i / 38;
    const x = radius * sin(u) * (1 - .24 * Math.max(y, 0));
    const eye = abs(x) - .37;
    let z = radius * cos(u);
    z += bump(x,.16) * (.29*bump(y-.12,.11) + .16*bump(y,.24));
    z += .09*bump(abs(x)-.13,.08)*bump(y-.17,.055);
    z -= .11*bump(eye,.24)*bump(y+.12,.085);
    z += .085*bump(eye,.3)*bump(y+.24+.2*eye,.065);
    z += .08*bump(eye-.1,.25)*bump(y-.08,.15);
    z += .18*bump(x,.43)*bump(y-.45,.33);
    const lip = y-.426+.42*x*x;
    z += .087*bump(x,.29)*(bump(lip-.05,.04)+bump(lip+.036,.03));
    z += .22*bump(x,.4)*bump(y-.79,.17);
    const angle = -.51;
    const light = .58 + .23*cos(u+.45) + .12*sin(y*9)
      + .38*bump(x, .13)*bump(y,.24)
      + .39*bump(eye,.29)*bump(y+.24+.2*eye,.06)
      + .30*bump(eye-.12,.25)*bump(y-.08,.12)
      + .24*bump(x,.24)*bump(lip-.045,.035);
    const shadow = .73*bump(eye,.23)*bump(y+.113-.32*eye*eye,.06)
      + .61*bump(x,.27)*bump(lip,.025) + .69*bump(x,.22)*bump(y-.21,.04)
      + .34*bump(x-.18,.09)*bump(y-.04,.15);
    points.push([581+317*(x*cos(angle)+z*sin(angle)),535+422*y+20*z,
      .4+1.65*light, Math.max(.06,light-shadow), u]);
  }
}
for (const [x,y,size,alpha,u] of points) {
  ctx.globalAlpha = Math.min(1,alpha);
  const glow = bump(y-574,72);
  ctx.fillStyle = 'rgb(' + [110+40*glow,143+100*glow+28*cos(u*3),255].join(',') + ')';
  ctx.beginPath();
  ctx.arc(x,y,size,0,Math.PI*2);
  ctx.fill();
}
