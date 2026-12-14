export function createYachiyo(THREE) {
  const T = THREE, PI = Math.PI, TAU = PI * 2;
  const { sin, cos, sqrt, abs, max, min, pow } = Math;
  const V = (x = 0, y = 0, z = 0) => new T.Vector3(x, y, z);
  const C = c => new T.Color(c);
  const root = new T.Group();
  root.name = "Tsukimi Yachiyo";

  function group(parent, x = 0, y = 0, z = 0) {
    const g = new T.Group();
    g.position.set(x, y, z);
    parent.add(g);
    return g;
  }

  function mat(color, roughness = .72, metalness = 0, extra = {}) {
    return new T.MeshStandardMaterial({
      color, roughness, metalness, side: T.DoubleSide, ...extra
    });
  }

  function mesh(parent, geometry, material) {
    const m = new T.Mesh(geometry, material);
    m.castShadow = true;
    m.receiveShadow = true;
    parent.add(m);
    return m;
  }

  const sphere = new T.SphereGeometry(1, 36, 26);
  function oval(parent, material, x, y, z, a, b, c) {
    const m = mesh(parent, sphere, material);
    m.position.set(x, y, z);
    m.scale.set(a, b, c);
    return m;
  }

  function surface(parent, material, nu, nv, fn, colorFn) {
    const positions = [], colors = [], indices = [];
    for (let j = 0; j <= nv; j++) {
      for (let i = 0; i <= nu; i++) {
        const u = i / nu, v = j / nv, p = fn(u, v);
        positions.push(p.x, p.y, p.z);
        if (colorFn) {
          const c = colorFn(u, v);
          colors.push(c.r, c.g, c.b);
        }
        if (i < nu && j < nv) {
          const a = j * (nu + 1) + i, b = a + nu + 1;
          indices.push(a, b, a + 1, a + 1, b, b + 1);
        }
      }
    }
    const geo = new T.BufferGeometry();
    geo.setAttribute("position", new T.Float32BufferAttribute(positions, 3));
    if (colorFn) geo.setAttribute("color", new T.Float32BufferAttribute(colors, 3));
    geo.setIndex(indices);
    geo.computeVertexNormals();
    return mesh(parent, geo, material);
  }

  function line(parent, material, points, radius, segments = 32) {
    const path = new T.CatmullRomCurve3(points.map(p => V(...p)));
    return mesh(parent, new T.TubeGeometry(path, segments, radius, 9, false), material);
  }

  const gradient = mat(0xffffff, .55, 0, { vertexColors: true });
  const skin = mat(0xffe4df, .83), blush = mat(0xf5a4ad, .85);
  const navy = mat(0x20234d), deep = mat(0x141733), indigo = mat(0x353567);
  const crimson = mat(0xbb3348), scarlet = mat(0xf05257);
  const violet = mat(0x674496), lilac = mat(0xa17bc8);
  const gold = mat(0xffd080, .31, .58), goldDark = mat(0xb77b40, .4, .46);
  const white = mat(0xfff9f6), mint = mat(0x85f5df), aqua = mat(0x14c7c6);
  const hair = mat(0xc8e7fb, .43), hairLight = mat(0xeaf7ff, .39);
  const hairShade = mat(0x80acd8, .52), pinkHair = mat(0xf4a8cf, .55);
  const ink = mat(0x24203e), lip = mat(0x914e67);
  const shine = mat(0xffffff, .18, 0, { emissive: 0xffffff, emissiveIntensity: .23 });

  function lock(parent, points, width, depth, colors, shape = .72) {
    const path = new T.CatmullRomCurve3(points.map(p => V(...p)));
    const palette = colors.map(C);
    return surface(parent, gradient, 16, 28, (u, t) => {
      const p = path.getPoint(t), tangent = path.getTangent(t);
      const side = V(-tangent.y, tangent.x, 0).normalize();
      const front = tangent.clone().cross(side).normalize();
      const f = pow(max(.00001, sin(PI * pow(t, 1.13))), shape);
      return p.addScaledVector(side, width * f * cos(TAU * u))
        .addScaledVector(front, depth * f * sin(TAU * u));
    }, (u, t) => {
      const f = t * (palette.length - 1), k = min(palette.length - 2, Math.floor(f));
      return palette[k].clone().lerp(palette[k + 1], f - k)
        .multiplyScalar(.89 + .11 * sin(TAU * u) + .065 * cos(2 * TAU * u));
    });
  }

  function dress(parent, y0, y1, r0, r1, zScale, waves, flare, colors, phase = 0) {
    return surface(parent, gradient, 96, 18, (u, t) => {
      const a = TAU * u, f = pow(t, 1.45);
      const r = r0 + (r1 - r0) * pow(t, .84)
        + flare * f * (cos(waves * a + phase) + .24 * cos(2 * waves * a + phase));
      return V(r * sin(a), y0 + (y1 - y0) * t + .034 * f * sin(waves * a + phase),
        zScale * r * cos(a));
    }, (u, t) => C(colors[0]).lerp(C(colors[1]), t)
      .multiplyScalar(.94 + .06 * cos(waves * TAU * u + phase)));
  }

  const body = group(root), upper = group(body, 0, 1.04, 0);
  const head = group(upper, 0, 1.105, .018);
  const skirt = group(body), sleeves = [], tails = [], eyes = [], loops = [];

  for (const s of [-1, 1]) {
    const foot = group(body, s * .158, .105, .025);
    foot.rotation.y = s * .14;
    oval(foot, deep, 0, -.044, .035, .122, .052, .19);
    oval(foot, white, 0, .015, .025, .107, .084, .162);
    oval(foot, white, 0, .155, -.012, .092, .18, .098);
    line(foot, crimson, [[-.09,.035,.105],[0,.086,.123],[.09,.035,.105]], .014);
    oval(foot, gold, 0, .084, .14, .023, .018, .015);
  }

  dress(skirt, .91, .235, .245, .596, .77, 12, .044, [0x087c99,0x34ded2]);
  dress(skirt, .88, .295, .265, .625, .78, 12, .052, [0x12babb,0x9ff9e1], .8);
  dress(skirt, .97, .395, .272, .59, .79, 10, .051, [0x146f94,0x17d1c4], .2);
  dress(skirt, .99, .49, .29, .532, .8, 10, .045, [0x174669,0x4ddfc9], .95);
  for (const s of [-1, 1]) {
    surface(skirt, navy, 28, 18, (u, t) => {
      const a = s * (.26 + u * 2.63 + .30 * t), r = .294 + .305 * t;
      return V(r * sin(a), 1.02 - t * (.445 + .12 * sin(PI * u)) + .035 * sin(5*PI*u)*t,
        r * .835 * cos(a));
    });
    for (let i = 0; i < 3; i++) {
      const a = s * (.74 + .29 * i);
      const gem = oval(skirt, aqua, .538*sin(a), .625-.033*i, .454*cos(a), .032,.05,.012);
      gem.rotation.y = a;
      gem.rotation.z = PI / 4;
    }
  }

  oval(upper, navy, 0, .184, 0, .35, .355, .246);
  oval(upper, skin, 0, .424, .006, .225, .181, .175);
  oval(upper, skin, 0, .49, 0, .132, .174, .13);
  for (const s of [-1, 1]) {
    line(upper, deep, [[s*.13,.55,.095],[s*.105,.443,.161],[0,.34,.21],[-s*.14,.225,.225]], .021);
    line(upper, crimson, [[s*.32,.406,.046],[s*.25,.345,.167],[s*.115,.246,.243],[-s*.08,.132,.24]], .041);
    line(upper, scarlet, [[s*.325,.418,.05],[s*.245,.361,.177],[s*.11,.262,.251],[-s*.084,.148,.248]], .012);
  }

  oval(upper, violet, 0, -.016, 0, .351, .153, .263);
  oval(upper, lilac, 0, .052, 0, .35, .041, .264);
  for (const s of [-1, 1]) {
    const bow = oval(upper, violet, s*.154, -.062, .256, .175,.105,.063);
    bow.rotation.z = s*.34;
    const fold = oval(upper, lilac, s*.141, -.04, .306, .112,.033,.014);
    fold.rotation.z = s*.3;
    lock(upper, [[s*.034,-.05,.268],[s*.12,-.145,.286],[s*.2,-.323,.321]],
      .074,.025,[0x8453ad,0x493471]);
  }
  oval(upper, gold, 0, -.054, .323, .061,.056,.027);
  oval(upper, aqua, 0, -.054, .347, .033,.033,.014);

  for (const s of [-1, 1]) {
    const arm = group(upper, s*.294, .36, 0);
    sleeves.push({ arm, s });
    oval(arm, navy, s*.058, -.075, .023, .155,.17,.16);
    const sleevePoint = (u,t,offset=0) => {
      const a = TAU*u, w = .125 + .078*t + offset, h = .133 + .173*t + offset;
      return V(s*(.036+.099*sin(PI*t)-.022*t) + w*cos(a),
        -.042-.218*t+h*sin(a)-.069*t*(1-sin(a)),
        .025+.318*t+.036*sin(a));
    };
    surface(arm, navy, 48, 20, (u,t) => sleevePoint(u,t));
    surface(arm, crimson, 48, 5, (u,t) => sleevePoint(u,.91+.09*t,.005));
    surface(arm, scarlet, 48, 4, (u,t) => sleevePoint(u,.978+.022*t,.009));
    surface(arm, crimson, 48, 10, (u,t) => {
      const p = sleevePoint(u,1);
      return p.lerp(V(s*.014,-.328,.299),t);
    });
    oval(arm, skin, -s*.061,-.209,.365,.092,.083,.088);
    for (let i=0;i<3;i++) {
      const p = sleevePoint(.50+s*.1,.29+i*.16,.006);
      oval(arm, indigo,p.x,p.y,p.z,.029,.041,.024).rotation.z = PI/4;
    }
  }

  const faceZ = (x,y) => .605*sqrt(max(.001,1-x*x/(.683*.683)-y*y/(.635*.635)));
  oval(head, skin, 0,0,0,.683,.635,.605);
  for (const s of [-1,1]) {
    oval(head, skin,s*.635,-.098,-.009,.091,.126,.078);
    oval(head, blush,s*.683,-.097,.036,.032,.067,.027);
  }

  function facePatch(parent, material, cx,cy,rx,ry,lift,bulge=0,tilt=0,colorFn) {
    return surface(parent,material,48,12,(u,v)=>{
      const a=TAU*u, dx=rx*v*cos(a), dy=ry*v*sin(a);
      const x=cx+dx, y=cy+dy+tilt*dx;
      return V(x,y,faceZ(x,y)+lift+bulge*(1-v*v));
    },colorFn);
  }

  function facialLine(parent, material, coords, radius, lift=.022) {
    return line(parent,material,coords.map(([x,y])=>[x,y,faceZ(x,y)+lift]),radius);
  }

  const eyeWhite = mat(0xfffbff,.35), pupil = mat(0x201e46,.27);
  const irisRim = mat(0x34305e,.35), irisGlow = mat(0x80f9ef,.29);
  const brow = mat(0x52658a), cheek = mat(0xf9a7b4,.9,0,{transparent:true,opacity:.46,depthWrite:false});
  for (const s of [-1,1]) {
    const cx=s*.257, cy=-.076;
    const eye=group(head), open=group(eye), closed=group(eye);
    eyes.push({open,closed,cy,s});
    facePatch(open,eyeWhite,cx,cy,.164,.148,.009,.015,s*.08);
    facePatch(open,irisRim,cx-s*.009,cy,.119,.144,.028,.016,s*.045);
    facePatch(open,gradient,cx-s*.009,cy-.004,.109,.132,.036,.017,s*.045,(u,v)=>{
      const h=.5+.5*v*sin(TAU*u);
      return h<.48 ? C(0x58eee3).lerp(C(0x537ac3),h/.48)
        : C(0x537ac3).lerp(C(0x30275f),(h-.48)/.52);
    });
    facePatch(open,pupil,cx-s*.009,cy+.025,.061,.087,.056,.009);
    facePatch(open,irisGlow,cx-s*.01,cy-.094,.057,.016,.058,.004);
    facePatch(open,shine,cx-.038,cy+.06,.039,.046,.068,.006);
    facePatch(open,shine,cx+.042,cy+.019,.015,.018,.067,.004);
    facePatch(open,shine,cx+.029,cy-.077,.012,.013,.066,.003);
    const lid = [[-.158,.008],[-.13,.079],[-.069,.132],[.025,.15],[.113,.119],[.164,.066],[.19,.09]];
    facialLine(open,ink,lid.map(([x,y])=>[cx+s*x,cy+y]),.018,.052);
    facialLine(open,ink,[[cx+s*.105,cy+.119],[cx+s*.162,cy+.108],[cx+s*.193,cy+.133]],.011,.049);
    facialLine(open,ink,[[cx+s*.15,cy+.074],[cx+s*.189,cy+.058],[cx+s*.205,cy+.07]],.009,.045);
    facialLine(open,brow,[[cx+s*.13,cy-.072],[cx+s*.096,cy-.113],[cx+s*.045,cy-.133]],.007,.031);
    facialLine(closed,ink,[[cx-s*.14,cy],[cx-s*.06,cy+.052],[cx+s*.035,cy+.063],[cx+s*.14,cy+.016]],.014,.029);
    facialLine(head,brow,[[cx-s*.124,.153],[cx-s*.048,.193],[cx+s*.035,.197],[cx+s*.107,.172]],.012,.018);
    facePatch(head,cheek,s*.375,-.25,.106,.045,.009,.002);
    for(let i=0;i<3;i++) {
      const x=s*(.332+i*.034);
      facialLine(head,blush,[[x-.008,-.258],[x+.004,-.236]],.004,.014);
    }
  }

  oval(head,skin,0,-.214,faceZ(0,-.214)+.003,.025,.018,.018);
  const smile=group(head), talking=group(head);
  facialLine(smile,lip,[[-.079,-.327],[-.041,-.346],[0,-.351],[.042,-.343],[.079,-.325]],.009,.014);
  facePatch(talking,mat(0x692f4c),0,-.343,.076,.052,.015,.006);
  facePatch(talking,mat(0xf28a9b),0,-.367,.052,.019,.024,.002);

  surface(head,gradient,96,40,(u,v)=>{
    const a=TAU*u, limit=1.12+1.22*pow((1-cos(a))*.5,.72);
    const b=.001+v*limit;
    return V(.739*sin(b)*sin(a),.035+.694*cos(b),.667*sin(b)*cos(a)-.032);
  },(u,v)=>C(0xe5f3ff).lerp(C(0x8eb6de),v*.86).multiplyScalar(.96+.04*cos(13*TAU*u)));

  for(const s of [-1,1]) {
    const tail=group(head,s*.55,.245,-.206);
    tails.push({tail,s});
    lock(tail,[[0,.08,0],[s*.144,-.12,-.027],[s*.214,-.473,.014],[s*.264,-.742,.066],[s*.16,-.963,.126]],
      .169,.106,[0xcde7ff,0xa7c8ee,0xdfb4e1,0xf5a9ce],.55);
    lock(tail,[[s*.026,.045,.057],[s*.102,-.24,.099],[s*.135,-.59,.13],[s*.077,-.87,.166]],
      .112,.06,[0xb5d9f6,0xefbdde,0xffb4d0],.62);
    lock(tail,[[s*.049,.014,-.036],[s*.244,-.25,-.041],[s*.317,-.62,.012],[s*.299,-.839,.065]],
      .074,.044,[0xd4ebff,0x91b8e0,0xdda8d3]);
    line(tail,hairLight,[[s*.032,.014,.097],[s*.154,-.269,.151],[s*.184,-.548,.157]],.008);

    const loop=group(head,s*.443,.477,-.102);
    loops.push({loop,s});
    loop.rotation.z=-s*.31;
    surface(loop,gradient,64,16,(u,v)=>{
      const a=TAU*u,b=TAU*v,r=.056+.018*cos(a-.4);
      return V((.207+r*cos(b))*sin(a),.111+(.237+r*cos(b))*cos(a),r*sin(b)+.025*sin(a));
    },(u,v)=>C(0x88acd4).lerp(C(0xe6f5ff),.5+.5*sin(TAU*v)));
    const arc=[];
    for(let i=0;i<=18;i++) {
      const a=-1.12+i*.112;
      arc.push([.235*sin(a),.111+.267*cos(a),.051+.025*sin(a)]);
    }
    line(loop,hairLight,arc,.009);
    oval(head,hairShade,s*.57,.365,-.038,.13,.105,.13);

    for(let i=0;i<2;i++) {
      const p=[s*.534,.39-i*.091,.074], q=[s*(.894-i*.043),.254-i*.112,.108];
      line(head,goldDark,[p,q],.024);
      line(head,gold,[[p[0],p[1]+.008,p[2]+.012],[q[0],q[1]+.008,q[2]+.012]],.016);
      const end=mesh(head,new T.BoxGeometry(.052,.069,.042),gold);
      end.position.set(q[0]+s*.023,q[1]-.007,q[2]);
      end.rotation.z=-s*.31;
    }

    lock(head,[[s*.19,.65,.08],[s*.48,.478,.253],[s*.634,.19,.244],[s*.643,-.158,.197],[s*.56,-.412,.25]],
      .139,.086,[0xe3f3ff,0xaccff2,0x8eb5de],.58);
    lock(head,[[s*.431,.45,.281],[s*.56,.206,.369],[s*.553,-.099,.36],[s*.528,-.328,.377],[s*.57,-.572,.378]],
      .049,.033,[0xe1f3ff,0xa5c7ed,0x82a8d6],.8);
  }

  const bangs=[
    [[-.035,.708,.055],[-.306,.576,.304],[-.525,.32,.373],[-.591,.028,.333],[-.549,-.132,.355]],
    [[.045,.705,.095],[-.182,.591,.363],[-.357,.389,.501],[-.459,.185,.469],[-.482,.009,.442]],
    [[.102,.678,.194],[-.042,.534,.463],[-.17,.34,.602],[-.279,.174,.592],[-.325,.091,.568]],
    [[.089,.654,.239],[.105,.503,.49],[.038,.302,.622],[-.056,.14,.642],[-.118,.067,.618]],
    [[.133,.648,.185],[.238,.494,.46],[.232,.321,.599],[.171,.165,.628],[.128,.066,.61]],
    [[.136,.671,.126],[.376,.527,.365],[.452,.322,.493],[.444,.151,.497],[.405,.035,.5]],
    [[.158,.68,.083],[.444,.52,.269],[.595,.286,.354],[.614,.019,.326],[.559,-.126,.343]]
  ];
  bangs.forEach((p,i)=>{
    lock(head,p,[.107,.116,.127,.13,.119,.115,.096][i],.056,
      [0xeaf6ff,0xc8e4fb,0xaacdf0,0x94bce7],.68);
  });
  line(head,hairLight,[[-.47,.381,.439],[-.358,.526,.409],[-.207,.623,.32],[-.088,.661,.248]],.011);
  line(head,hairLight,[[.201,.593,.347],[.298,.526,.433],[.359,.446,.478]],.008);
  line(head,hairShade,[[-.195,.414,.57],[-.267,.29,.59],[-.327,.183,.568]],.006);
  line(head,hairShade,[[.312,.428,.517],[.347,.313,.562],[.366,.19,.557]],.006);

  const plush=group(upper,0,.064,.447);
  const plushPink=mat(0xf58cab,.91), plushLight=mat(0xffb4c6,.9);
  const plushDark=mat(0xd96991,.88), bead=mat(0x271f38,.2);
  oval(plush,plushPink,0,.015,0,.28,.226,.177);
  oval(plush,plushLight,0,-.077,.088,.204,.115,.094);
  for(const s of [-1,1]) {
    const ear=oval(plush,plushPink,s*.226,.15,-.006,.094,.142,.053);
    ear.rotation.z=-s*.58;
    const inner=oval(plush,plushDark,s*.236,.157,.038,.05,.093,.019);
    inner.rotation.z=-s*.58;
    oval(plush,bead,s*.112,.047,.165,.027,.034,.02);
    oval(plush,shine,s*.112-.006,.059,.183,.008,.01,.006);
    oval(plush,plushDark,s*.162,.001,.145,.031,.014,.012);
  }
  for(let i=0;i<8;i++) {
    const a=TAU*i/8;
    const tentacle=oval(plush,plushPink,.216*sin(a),-.15,.119*cos(a),.084,.074,.079);
    tentacle.rotation.z=.36*sin(a);
  }
  line(plush,lip,[[-.035,.003,.18],[0,-.012,.184],[.035,.003,.18]],.006);
  oval(plush,plushLight,-.071,.171,.112,.047,.022,.018);

  const clamp=x=>max(0,min(1,x));
  function update(timeSeconds,state="idle") {
    const t=Number.isFinite(timeSeconds)?timeSeconds:0;
    const mode=typeof state==="string"?state:(state?.mode||state?.state||"idle");
    const happy=mode==="happy", thinking=mode==="thinking";
    const speaking=mode==="speaking", error=mode==="error";
    const breath=sin(t*2.32), sway=sin(t*1.54);
    const bounce=happy?.032*(1-cos(t*6.4)):0;
    body.position.y=bounce;
    upper.position.y=1.04+.009*breath;
    upper.rotation.z=.012*sway+(thinking?.038:0);
    upper.rotation.x=.009*breath;
    head.rotation.y=.046*sin(t*1.17)+(thinking?-.19:0)+(error?.074*sin(t*13):0);
    head.rotation.z=.026*sin(t*1.63)+(thinking?.15:happy?-.075:error?-.09:0);
    head.rotation.x=.018*sin(t*1.9)+(thinking?-.067:error?.12:happy?-.035:0);
    skirt.rotation.y=.018*sin(t*1.52-.34);
    skirt.scale.x=skirt.scale.z=1+.006*breath+.015*bounce;
    const cycle=((t+1.13)%4.37+4.37)%4.37;
    const blink=max(0,1-abs(cycle-.12)/.105);
    const openness=happy?0:1-blink;
    for(const e of eyes) {
      e.open.visible=openness>.32;
      e.closed.visible=!e.open.visible;
      const scale=.55+.45*openness;
      e.open.scale.y=scale;
      e.open.position.y=e.cy*(1-scale);
      e.open.position.z=(1-scale)*.045;
    }
    const mouth=speaking?.38+.62*abs(sin(t*12.3)*cos(t*3.7)):happy?.86:error?.46:0;
    talking.visible=mouth>.05;
    smile.visible=!talking.visible;
    talking.scale.y=max(.1,mouth);
    talking.position.y=-.343*(1-talking.scale.y);
    talking.position.z=.013*(1-talking.scale.y);
    plush.position.y=.064+.006*sin(t*2.32+.4)+(happy?.014*sin(t*6.4):0);
    plush.rotation.z=.022*sin(t*1.7)+(thinking?.07:0);
    for(const {arm,s} of sleeves) {
      const wave=happy&&s===1;
      arm.rotation.z=s*(.032*sin(t*2.32-.4)+(wave?.68+.34*sin(t*7.2):0));
      arm.rotation.x=wave?-.42+.13*cos(t*7.2):.018*breath;
      arm.rotation.y=s*(wave?.23:.008*sin(t*1.7));
    }
    for(const {tail,s} of tails) {
      tail.rotation.z=.049*sin(t*1.63-.67)+s*.024*sin(t*2.32-.48)
        +(happy?s*.084*sin(t*6.4-.75):0);
      tail.rotation.x=.036*sin(t*1.91-.8)+.015*s*sway;
      tail.rotation.y=s*.035*cos(t*1.54-.51);
    }
    for(const {loop,s} of loops) {
      loop.rotation.z=-s*.31+.014*sin(t*1.63-.44)+(happy?s*.035*sin(t*6.4-.5):0);
    }
  }

  update(0,"idle");
  return {root,update};
}