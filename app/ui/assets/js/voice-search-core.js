/* PATCH 005: pure, offline catalog search. No model I/O or network. */
(function(root){
  'use strict';
  const normalize=v=>String(v??'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/g,'d').replace(/[^\p{L}\p{N}]+/gu,' ').trim();
  const names={};
  function display(code,type,locale='vi'){
    const key=[code,type,locale].join('|');if(key in names)return names[key];
    try{return names[key]=new Intl.DisplayNames([locale],{type,fallback:'none'}).of(code)||'';}catch(_){return '';}
  }
  const langLabel=code=>display(String(code).split(/[-_]/)[0],'language')||code;
  const countryAliases={CN:'China Trung Quốc 中国',TW:'Taiwan Đài Loan',HK:'Hong Kong Hồng Kông',VN:'Vietnam Việt Nam',US:'United States USA Mỹ Hoa Kỳ',GB:'United Kingdom UK Anh Quốc',KR:'South Korea Hàn Quốc',JP:'Japan Nhật Bản',DE:'Germany Đức',FR:'France Pháp',RU:'Russia Nga',ES:'Spain Tây Ban Nha',IT:'Italy Ý',TH:'Thailand Thái Lan',ID:'Indonesia',IN:'India Ấn Độ',BR:'Brazil',MX:'Mexico',PT:'Portugal Bồ Đào Nha'};
  const concepts=[
    ['language','zh',['tieng trung','trung quoc','tieng hoa','chinese','mandarin','zh cn','中文','普通话']],
    ['language','vi',['tieng viet','viet nam','vietnamese','vi vn','vietnam']],
    ['language','en',['tieng anh','english']],['language','ja',['tieng nhat','nhat ban','japanese','日本語']],
    ['language','ko',['tieng han','han quoc','korean','한국어']],['language','fr',['tieng phap','french']],
    ['language','de',['tieng duc','german']],['language','ru',['tieng nga','russian']],
    ['gender','female',['giong nu','nu','female','woman']],['gender','male',['giong nam','nam','male','man']],
    ['style','story',['doc truyen','ke chuyen','storytelling','narration','narrator']],
    ['style','sweetcandidate',['de thuong','cute','kawaii']],['style','warm',['tram am','tram','warm','deep']],['style','soft',['diu dang','diu ngot','sweet','soft','healing']],
    ['style','review',['review phim','thuyet minh','review','clear']],['style','horror',['truyen ma','kinh di','horror','mystery','bi an']],
    ['style','young',['tre trung','young','youth','bright']],['style','chat',['hoi thoai','conversation','dialogue']],
    ['style','emotional',['tinh cam','truyen cam','emotional','cam xuc']],
    ['light','light',['may yeu','model nhe','dung luong thap']],['status','installed',['da tai','san sang','installed']],
    ['status','downloadable',['co the tai','chua tai','downloadable']]
  ];
  const phraseList=concepts.flatMap(([kind,value,phrases])=>phrases.map(phrase=>({kind,value,phrase}))).sort((a,b)=>b.phrase.length-a.phrase.length);
  const has=(hay,needle)=>(' '+hay+' ').includes(' '+needle+' ');
  const styleMap={sweetcandidate:['nu de thuong ung vien nghe thu'],story:['ke chuyen','storytelling','narration','narrator','doc truyen'],warm:['tram','am','warm','deep'],soft:['diu dang','diu ngot','sweet','soft','healing'],review:['review','thuyet minh','clear'],horror:['kinh di','horror','mystery','bi an'],young:['tre','young','youth','bright'],chat:['hoi thoai','conversation','dialogue'],emotional:['tinh cam','truyen cam','emotional','cam xuc']};
  function index(voices){return (voices||[]).map(v=>{
    const locale=String(v.locale||'').replace(/_/g,'-'), lang=String(v.language||locale.split('-')[0]).split(/[-_]/)[0].toLowerCase(), region=locale.split('-').find((p,i)=>i>0&&/^[A-Za-z]{2}$/.test(p))?.toUpperCase()||'';
    const g=normalize(v.gender), gender=['nu','female','woman'].includes(g)?'female':['nam','male','man'].includes(g)?'male':'unknown';
    const meta=v.metadata||{}, styleText=normalize([...(v.styles||[]),meta.role_hint].join(' '));
    const styles=new Set(Object.entries(styleMap).filter(([,terms])=>terms.some(t=>has(styleText,t))).map(([k])=>k));
    const language=normalize([lang,locale,display(lang,'language'),display(lang,'language','en')].join(' '));
    const country=normalize([v.country,region,display(region,'region'),display(region,'region','en'),countryAliases[region]].join(' '));
    const name=normalize(v.name);const search=normalize([name,v.voice_id,language,country,styleText,gender,v.gender,v.description,v.engine,v.source_provider].join(' '));
    return {v,lang,gender,styles,name,search,language,country};
  });}
  function parse(query){let remaining=' '+normalize(query)+' ';const rules=[];for(const p of phraseList){const target=' '+p.phrase+' ';if(!remaining.includes(target))continue;rules.push(p);remaining=remaining.split(target).join(' ');}return {rules,words:remaining.trim().split(/\s+/).filter(w=>w&&!['giong','voice','tim','doc','cho'].includes(w))};}
  const available=v=>v.installed||v.downloadable;
  const size=v=>Number(v.metadata?.model_total_bytes)>0?Number(v.metadata.model_total_bytes):Infinity;
  const grade=v=>({'S+':12,S:11,'A+':10,A:9,'A-':8,'B+':7,B:6,'B-':5,C:3})[String(v.metadata?.quality_grade||'').toUpperCase()]||0;
  const rank=v=>Number(v.metadata?.featured_rank??999);
  function detectLanguage(text){const s=String(text||'').slice(0,1500);if(/[\u3040-\u30ff]/.test(s))return 'ja';if(/[\uac00-\ud7af]/.test(s))return 'ko';if(/[\u3400-\u9fff]/.test(s))return 'zh';if(/[ăâđêôơưàảãạằắặầấậễệềếộồốỡợờớựừứỹỵỳỷỉĩị]/i.test(s))return 'vi';if(/[\u0400-\u04ff]/.test(s))return 'ru';return '';}
  function filter(rows,options={}){
    const {rules,words}=parse(options.query);const sort=options.sort||'recommended';const light=rules.some(r=>r.kind==='light');const scores=[];
    for(const d of rows){const v=d.v;if(options.language&&v.language!==options.language||options.locale&&v.locale!==options.locale||options.country&&v.country!==options.country||options.gender&&v.gender!==options.gender||options.style&&!(v.styles||[]).includes(options.style))continue;
      if(options.availability==='installed'&&!v.installed||options.availability==='downloadable'&&(v.installed||!v.downloadable)||options.availability==='available'&&!available(v)||options.availability==='unavailable'&&v.availability!=='unavailable')continue;
      if(options.collection==='favorites'&&!v.favorite||options.collection==='recent'&&!v.recent_at)continue;
      if(options.collection==='vieneu'&&v.source_provider!=='vieneu')continue;
      if(options.size){const n=size(v)/1000000;if(options.size==='unknown'){if(Number.isFinite(n))continue;}else{const [lo,hi]=options.size.split('-');if(!Number.isFinite(n)||n<Number(lo)||(hi!=='inf'&&n>=Number(hi)))continue;}}
      if(options.collection==='international'&&d.lang==='vi')continue;
      if(options.collection==='vietnam'&&d.lang!=='vi')continue;
      if(options.collection==='sweet'&&(d.gender!=='female'||!d.styles.has('sweetcandidate')))continue;
      if(options.collection==='female'&&d.gender!=='female'||options.collection==='male'&&d.gender!=='male')continue;
      if(['story','warm','soft','review','horror','young','chat','emotional'].includes(options.collection)&&!d.styles.has(options.collection))continue;
      let score=0,match=true;for(const r of rules){if(r.kind==='language'&&d.lang!==r.value||r.kind==='gender'&&d.gender!==r.value||r.kind==='style'&&!d.styles.has(r.value)||r.kind==='status'&&(r.value==='installed'?!v.installed:!v.downloadable||v.installed)){match=false;break;}score+=10;}
      if(!match)continue;for(const word of words){if(!d.search.includes(word)){match=false;break;}score+=d.name===word?25:has(d.name,word)?12:has(d.search,word)?5:1;}if(!match)continue;
      scores.push({d,score});
    }
    const ready=v=>v.installed?2:v.downloadable?1:0;
    const recommendation=v=>ready(v)*100+Number(!!v.favorite)*35+Math.min(Number(v.recent_use_count||0),20)*3+Number(!!v.recent_at)*10+Number(!!v.metadata?.featured)*10+grade(v);
    scores.sort((a,b)=>{const x=a.d.v,y=b.d.v;let c=0;
      if(sort==='name')c=String(x.name).localeCompare(String(y.name),'vi');
      else if(sort==='recent')c=Number(y.recent_at||0)-Number(x.recent_at||0);
      else if(sort==='used')c=Number(y.recent_use_count||0)-Number(x.recent_use_count||0);
      else if(sort==='installed')c=ready(y)-ready(x);
      else if(sort==='lightest'||light)c=size(x)===size(y)?0:size(x)-size(y);
      else if(sort==='heaviest')c=size(x)===size(y)?0:!Number.isFinite(size(x))?1:!Number.isFinite(size(y))?-1:size(y)-size(x);
      else if(sort==='quality')c=grade(y)-grade(x);
      else c=b.score-a.score||Number(b.d.lang===options.suggestedLanguage)-Number(a.d.lang===options.suggestedLanguage)||recommendation(y)-recommendation(x)||rank(x)-rank(y);
      return c||String(x.name).localeCompare(String(y.name),'vi')||String(x.voice_id).localeCompare(String(y.voice_id));});
    return scores.map(x=>x.d.v);
  }
  const api={index,filter,normalize,parse,langLabel,detectLanguage};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.LunaVoiceSearch=api;
})(typeof window!=='undefined'?window:globalThis);
