'use strict';
// Ключ существует лишь в памяти текущей вкладки, включая запросы отмены при её закрытии.
const studioSession=uuid();
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[ch]));
const enc = id => {
  const value=String(id);
  if(!value||value==='.'||value==='..')throw Error('Недопустимый идентификатор.');
  return encodeURIComponent(value);
};
const icon = name => name ? `<svg class="ico" aria-hidden="true"><use href="#${name}"/></svg>` : '';
const button = (act, label, glyph='', id='', css='', attributes='') =>
  `<button type="button" class="${css}" data-act="${act}" data-id="${esc(id)}" ${attributes}>${icon(glyph)}${esc(label)}</button>`;
const add = (kind, label) => button(kind,label,'plus','','small');
const remove = (kind,id) => button(kind,'Удалить','close',id,'danger small flat');
const empty = (title, hint='', action='', glyph='file') => `<div class="empty">
  <span>${icon(glyph)}</span><strong>${esc(title)}</strong>${hint?`<p>${esc(hint)}</p>`:''}${action}</div>`;
const panel = (title, body, note='', actions='') => `<section class="panel">
  <div class="row lead"><div><h2>${esc(title)}</h2>${note?`<p class="hint">${esc(note)}</p>`:''}</div>${actions}</div>${body}</section>`;
const pill = (text, tone='') => `<span class="pill ${tone}">${esc(text)}</span>`;
const tags = {
  window:'Вне рабочего окна',cross_campaign:'Пауза между кампаниями',attempt_limit:'Лимит попыток', 
  held:'Удерживается',admitted:'Допущено',blocked_contact:'Запрет звонка',pause:'Пауза',late:'Срок истёк',
  draft:'Черновик', active:'Активно', running:'В работе', completed:'Завершено', done:'Готово',
  complete:'Завершить', answered:'Ответили', no_answer:'Нет ответа', busy:'Занято', paused:'На паузе',
  pending:'Ожидает', ready:'Готово', failed:'Ошибка', accepted:'Принято', duplicate:'Дубликат',
  error:'Ошибка', blocked:'Запрещено', queued:'В очереди', cancelled:'Отменено', canceled:'Отменено',
  retry:'Повторить', callback_evening:'Вечером', schedule_date:'На дату', manager_review:'Разбор',
  refused_non_target:'Не подходит',refused_do_not_call:'Больше не звонить',
  non_target:'Не подходит', do_not_call:'Больше не звонить', unknown:'Неизвестно',
  connected:'Соединение', reserved:'Резерв', dialing:'Набор', ringing:'Гудки', talking:'Разговор',
  conversation:'Разговор', waiting:'Ожидание', reconciling:'Сверка', overdue:'Просрочено',
  missing:'Не заполнено', unavailable:'Недоступно', processing:'Готовится', preparing:'Готовится',
  user:'Собеседник', caller:'Собеседник', assistant:'Менеджер', robot:'Менеджер', agent:'Менеджер',
  inbound:'Входящая', outbound:'Исходящая', published:'Опубликовано', refused:'Отказ',
  read:'Чтение', write:'Запись', ok:'Выполнено', confirmed:'Подтверждено', applied:'Применено',
  manager:'Менеджер', campaign:'Кампания', run:'Запуск', owner:'Владелец', contact_locked:'Номер занят',
  wait:'Ожидание', idle:'Нет запусков', initial:'Первичный контакт', allowed:'Разрешено', dial:'Набор',
  stopped:'Остановлено', protected:'Мощность защищена', technical_error:'Технический сбой',
  manager_paused:'Менеджер на паузе', campaign_paused:'Кампания на паузе', run_paused:'Запуск на паузе',hold:'Удержание',reconciliation:'Нужна сверка',active_attempt:'Идёт попытка',manager_changed:'Смена менеджера',
  oats:'Линия ОАТС', compute:'Голосовые вычисления',customer:'Собеседник', platform:'Платформа', voice:'Голосовые вычисления', did:'Исходящий номер', profile:'ОАТС',
  created:'Создано',started:'Запущено',updated:'Обновлено',rejected:'Отклонено',invalid:'Ошибка в данных',skipped:'Пропущено',
  prices:'Проверка цен',availability:'Проверка наличия',in:'Входящая',out:'Исходящая',operator:'Собеседник',
  pause_minutes:'Пауза между звонками',cross_campaign_minutes:'Между кампаниями',capacity:'Лимит мощности',resource_limit:'Нет свободных ресурсов',
  allowed_now:'Сейчас разрешено',attempts_exhausted:'Попытки исчерпаны',scheduled:'Запланировано',locked:'Заблокировано',
  hold_for_review:'Требуется проверка',admit:'Допустить',deny:'Отказать',rescheduled:'Перенесено',released:'Освобождено',
  no_attempt:'Попытки не было',none:'Нет',stop:'Остановить',keep:'Сохранить',started_at:'Начало',
  eq:'Равно',is_null:'Не заполнено',any_null:'Не заполнено в одной из строк',empty_array:'Нет позиций',
  string:'Текст',number:'Число',enum:'Список',boolean:'Да или нет',datetime:'Дата и время','array<object>':'Таблица позиций',
  offer:'Предложение', retry_busy:'Повтор при занятости', retry_no_answer:'Повтор при недозвоне'
};
const word = v => v==='catalogue'?'Поиск в справочниках':Object.hasOwn(tags,v) ? tags[v] : v;
const stage = v => pill(word(v ?? '—'),['failed','blocked','error','overdue','do_not_call','refused_do_not_call'].includes(v)?'red':
  ['active','running','completed','accepted','answered','ready','applied','published'].includes(v)?'green':'');
const query = new URLSearchParams(location.search);
const pages = [['team','Менеджеры и кампании','ИИ-менеджеры и кампании'],['phone','Телефония и очередь'],
  ['board','Воронка и отказы','Воронка, таблицы и база отказов'],['time','Журнал звонков']];
const root = $('#workspace'), modal = $('#dialog'), notice = $('#notice');
const S = {tree:null, page:[0,1,2,3].includes(Number(query.get('screen'))-1)?Number(query.get('screen'))-1:0,
  manager:null,c:null,p:null,tab:'dialogue',queue:null,dirty:false,run:'',filters:{},mode:'board',
  rows:[],refusals:[],attempts:[],selected:[],docs:[],example:null,checked:new Set(),scope:'campaign'};
const campaign = suffix => `/campaigns/${enc(S.c.id)}${suffix}`;
const tpl = k => k==='blank'?'С чистого листа':k==='rental'?'Прокат':k==='agro'?'Агро':k;
const list = x => Array.isArray(x)?x:[];
const names = {
  stock:'Свободно сейчас',catalog_id:'Каталог',link:'Ссылка',request_id:'Запрос',category:'Категория',basis_label:'Условия поставки',commercial:'Коммерческий источник',crop:'Культура',price:'Цена',document_id:'Документ',locator:'Строка источника',
  resource:'Продукция',period:'Период',vat:'НДС',valid_from:'Действует с',valid_until:'Действует до',owner_id:'Владелец',knowledge_version:'Версия базы знаний',
  session_id:'Сеанс',manager_version:'Версия профиля',model:'Модель',blocks:'Настройки',profile:'Профиль',delivery:'Телефония',
  actions:'Действия',dialogue:'Диалог',schema:'Структура карточки',funnel:'Воронка',knowledge_base:'База знаний',role:'Роль',goal:'Цель',script:'Сценарий',
  mode:'Режим',subject:'Тема',individual_required:'Индивидуальный сценарий',label:'Подпись',options:'Варианты',when:'Условие',op:'Сравнение',rule_id:'Код правила',
  busy_rule_id:'Правило при занятости',refusal_routes:'Маршруты отказа',positions_field:'Таблица позиций',position:'Должность',voice:'Голос',
  language:'Язык',timezone:'Часовой пояс',style:'Стиль',pace:'Темп',pronunciation:'Произношение',instructions:'Инструкции',
  limit:'Предел',weight:'Вес в очереди',dids:'Разрешённые номера',did:'Исходящий номер',default_did:'Основной номер',skills:'Навыки',skill:'Навык',
  days:'Дни',window_start:'Начало рабочего окна',window_end:'Конец рабочего окна',evening_start:'Начало вечера',busy_policy:'Если занято',
  busy_minutes:'Повтор при занятости, мин',no_answer_minutes:'Повтор при недозвоне, мин',attempt_limit:'Лимит попыток',outcome:'Итог',
  direction:'Направление',replaces:'Исправляет',recording:'Запись',refusal_id:'Отказ',call_id:'Звонок',tool_call_id:'Обращение к инструменту',
  warnings:'Предупреждения',result:'Результат',revision:'Редакция',turn_count:'Пар реплик',speaker:'Участник',audio_start_ms:'Начало записи, мс',
  audio_end_ms:'Конец записи, мс',field:'Поле',parameters:'Параметры',params:'Параметры',target:'Цель',start_char:'Начало цитаты',end_char:'Конец цитаты',
  resource_key:'Ресурс',priority:'Приоритет',failure_count:'Неудачных уточнений',required:'Обязательно',reason_code:'Основание',
  admissions:'Журнал решений',line_status:'Состояние линии',scheduled_at:'Плановое время',
  deadline:'Крайний срок',protected:'Защищено',at_risk:'Под риском',conflict_at:'Конфликт',settings_version:'Версия настроек',
  spent_before:'Затрачено до решения',spent_after:'Затрачено после решения',name:'Название',type:'Тип',version:'Версия',manager_id:'Менеджер',campaign_id:'Кампания',
  fields:'Поля',items:'Позиции',contact_id:'Контакт',run_id:'Запуск',attempt_id:'Попытка',item_id:'ID позиции',
  technical_status:'Статус связи',business_outcome:'Итог',next_action:'Следующее действие',stage:'Этап',refusal_status:'Статус отказа',
  enterprise:'Предприятие',urgent:'Срочно',incomplete:'Неполно',status:'Статус',reason:'Причина',body:'Содержание',
  phone:'Телефон',line_id:'Линия',occurred_at:'Время',started_at:'Начало',ended_at:'Окончание',
  callback_at:'Перезвонить',checked_at:'Проверено',next_check_at:'Проверить задание',
  dial_not_before:'Набор не ранее',source:'Источник',sources:'Источники',previous:'Прежнее значение',current:'Сейчас',
  old:'Было',new:'Стало',before:'До',after:'После',value:'Значение',unit:'Единица',evidence:'Доказательство',
  quote:'Цитата',changes:'Изменения',scope:'Область',trigger:'Условие',why:'Причина',text:'Текст',question:'Вопрос',
  dialogue:'Диалог',funnel:'Воронка',actions:'Инструменты',delivery:'Доставка',schema:'Схема',
  voice:'Голос',timezone:'Часовой пояс',knowledge_base:'База знаний',rule_id:'Правило',role:'Роль',goal:'Цель',
  script:'Сценарий',profile:'Профиль',dids:'Номера',limit:'Лимит',skills:'Навыки',label:'Подпись',id:'ID',
  did:'Исходящий номер',manager_version:'Версия менеджера',published_version:'Версия публикации',
  line_events:'События на линии',run_version:'Версия запуска',snapshot_id:'Версия настроек',phone_e164:'Номер телефона',
  activity:'Состояние контакта',axes:'Четыре оси',tables:'Таблицы',
  receipt:'Квитанция',clock:'Время',decision:'Решение',limiter:'Ограничитель',basis:'Основание',
  note:'Комментарий',due_at:'Срок',state:'Состояние',job_id:'Задание',plan_version:'Версия плана',
  source_id:'Источник',tool_id:'Инструмент',external_id:'Внешний ID',at_ms:'Время, мс',
  start_ms:'Начало, мс',end_ms:'Конец, мс',at:'Отметка времени',event_id:'Событие',kind:'Тип',compatible:'Совместимо',
  utterance_id:'Реплика',track_id:'Дорожка',turn_id:'Ход разговора',key:'Ключ',organization:'Организация',
  scenario:'Сценарий',tables_count:'Число таблиц',tools:'Инструменты',identity:'Представление',
  required_before_call:'До звонка',ask_in_call:'Спросить',required_for_completion:'Полный результат',
  before_call:'До звонка',ask:'Выяснить',missing:'Не заполнено',can_call:'Можно звонить',complete:'Заполнено',
  stages:'Этапы',rules:'Правила',triggers:'Следующие действия',fragment:'Фрагмент',branches:'Ветки разговора',
  objections:'Возражения',recording_state:'Запись',config_version:'Версия настроек',card_version:'Версия карточки'};
const zone = () => S.c?.blocks.delivery.timezone || S.p?.timezone || 'UTC';
function date(value) {
  if(!value) return '—';
  try {
    return new Intl.DateTimeFormat('ru-RU',{timeZone:zone(),day:'2-digit',month:'2-digit',year:'numeric',
      hour:'2-digit',minute:'2-digit',second:'2-digit',timeZoneName:'short'}).format(new Date(value));
  } catch {return value;}
}
const translatedKeys=new Set(['decision','kind','status','technical_status','state','scope','limiter','reason','basis','speaker','direction',
  'op','next_action','type','refusal_status','activity','skill','skills','recording_state','outcome','mode','business_outcome']);
function details(data,depth=0,property='') {
  if (data===undefined) return '—';
  if (data===null) return '<span class="muted">Не указано</span>';
  if (typeof data==='boolean') return data?'Да':'Нет';
  if (typeof data!=='object') return esc(typeof data==='string' && /^\d{4}-\d\d-\d\dT\d\d:/.test(data)?date(data):translatedKeys.has(property)?word(data):data);
  if(depth>10) return 'Слишком глубокая вложенность';
  if(Array.isArray(data))return data.length?data.map(x=>`<div class="value">${details(x,depth+1,property)}</div>`).join(''):'Нет записей';
  const entries = Object.entries(data).filter(([k])=>!/password|authorization|cookie|secret|token|api[_-]?key/i.test(k));
  return entries.length?`<dl>${entries.map(([key,v])=>`<dt>${esc(Object.hasOwn(names,key)?names[key]:key)}</dt><dd>${details(v,depth+1,key)}</dd>`).join('')}</dl>`:'Нет данных';
}
function table(headers, rows,cl='') {
  return `<div class="scroll"><table class="${cl}"><thead><tr>${headers.map(h=>`<th scope="col">${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function options(choices,value) {
  return choices.map(c=>{
    const [v,label] = Array.isArray(c)?c:[c,c];
    return `<option value="${esc(v)}"${String(v)===String(value??'')?' selected':''}>${esc(label)}</option>`;
  }).join('');
}
const box = (text, html, cls='')=>`<label class="control ${cls}"><span>${esc(text)}</span>${html}</label>`;
const input = (label,name,value='',type='text',attrs='',cl='')=>box(label,`<input name="${esc(name)}" type="${type}" value="${esc(value)}" ${attrs}>`,cl);
const select = (label,name,opts,v='',attrs='',cl='')=>box(label,`<select name="${esc(name)}" ${attrs}>${options(opts,v)}</select>`,cl);
const get = path=>path.split('.').reduce((obj,key)=>obj?.[key],S);
function set(path,value) {
  const keys=path.split('.'),key=keys.pop();
  if(!['c','p','example','docs','pairs'].includes(keys[0])||[...keys,key].some(k=>['constructor','prototype','__proto__'].includes(k)))throw Error('Недопустимый ключ');
  const obj=keys.reduce((o,k)=>o[k],S);
  obj[key]=value;
}
function field(path,label,type='text',choices=[],extra='',cls='') {
  let value=get(path);
  const a=`data-bind="${esc(path)}" data-kind="${type}" ${extra}`;
  if(type==='select')return select(label,path,choices,value,a,cls);
  if(type==='check')return `<label class="check"><input type="checkbox" ${a} ${value?'checked':''}> ${esc(label)}</label>`;
  if(type==='area')return box(label,`<textarea rows="4" ${a}>${esc(value)}</textarea>`,cls);
  if(type==='list')value=list(value).join(', ');
  return input(label,path,value,type==='list'?'text':type,a,cls);
}
const grid=(content,cls='')=>`<div class="grid ${cls}">${content}</div>`;
const tabs=(entries,value,act)=>`<div class="tabs">${entries.map(([id,text])=>button(act,text,'',id,
  id===value?'selected':'',`aria-pressed="${id===value}"`)).join('')}</div>`;
function wipeErrors(){notice.hidden=true; $('#dialog-error')?.replaceChildren();}
let timer, busy=false;
let voiceURL=null, currentTurn=null;
function releasePreview(){
  if(voiceURL){URL.revokeObjectURL(voiceURL);voiceURL=null;}
}
function voiceField(){
  const studio=S.tree.studio, voices=list(studio?.voices);
  if(!studio?.tts)return field('p.voice','Голос');
  const unknown=voices.includes(S.p.voice)?[]:[['','Выберите доступный голос']];
  return field('p.voice','Голос','select',[...unknown,...voices],'required');
}
function profileVoice(){
  if(!S.tree.studio?.tts)return '<p class="hint">Проверка голоса доступна, когда на сервере подключён локальный синтез речи.</p>';
  return `<div class="studio"><p class="hint">Сохраните профиль, введите фразу и прослушайте голос без звонка. Для проверки диалога откройте «Проверка» в опубликованной кампании.</p><form id="voice-form" class="inline">
    ${input('Фраза для прослушивания','text','','text','maxlength="300" placeholder="Введите до 300 символов"')}
    <button type="submit">${icon('wave')} Прослушать</button></form>
    <div role="status" id="studio-status"></div><div id="preview-audio"></div></div>`;
}

let priceGrant=null, priceTimer;
function priceContext(p){
  const c=S.c;
  return !!(c&&S.page===0&&S.tab==='simulate'&&S.tree.studio?.llm&&c.template==='agro'&&
    p.campaign_id===c.id&&p.manager_id===S.manager.id&&p.config_version===c.published_version&&
    p.manager_version===c.published_manager_version&&p.source_id===c.published_source_id&&
    p.knowledge_version===c.knowledge_version&&p.knowledge_version===c.published_knowledge_version);
}
const currentPriceGrant=()=>priceGrant&&priceContext(priceGrant)&&Date.parse(priceGrant.expires_at)>Date.now();
function priceStatus(){
  if(!S.tree.studio?.llm||!S.tree.studio?.tts||S.c?.blocks.dialogue.collect||S.c?.template!=='agro')return '';
  const c=S.c;
  const note=!c.published_source_id?'В сценарии укажите источник цен и опубликуйте кампанию.':
    c.published_knowledge_version!==c.knowledge_version?'База знаний изменилась. Опубликуйте кампанию повторно.':'';
  if(currentPriceGrant()){
    const p=priceGrant;
    return `<div class="row"><div><strong>Прайс подтверждён · ${esc(p.source_id)}</strong>
      <p class="hint">База знаний ${esc(p.knowledge_version)} · до ${esc(date(p.expires_at))}</p></div>
      ${button('price-reset','Отозвать разрешение','close','','small')}</div>`;
  }
  return `<div class="row"><div><strong>Справочные цены${c.published_source_id?' · '+esc(c.published_source_id):''}</strong>
    <p class="hint">${esc(note||'Для ответа о стоимости проверьте коммерческий источник кампании. Без подтверждения менеджер не назовёт цену.')}</p></div>
    ${note?'':button('price-preview','Проверить прайс','file','','small')}</div>`;
}
function forgetPrices(){
  const grant=priceGrant;
  if(!grant)return;
  priceGrant=null;clearTimeout(priceTimer);
  S.history=[];
  const audio=$('#preview-audio audio');
  if(audio){audio.pause();audio.removeAttribute('src');}
  releasePreview();$('#preview-audio')?.replaceChildren();$('#conversation')?.replaceChildren();
  if($('#price-status'))$('#price-status').innerHTML=priceStatus();
  return grant;
}
async function revokePrices(warn=true){
  const grant=forgetPrices();
  if(!grant)return;
  try{
    const reply=await api('/campaigns/'+enc(grant.campaign_id)+'/prices/revoke','POST',
      {price_approval:grant.price_approval},false,AbortSignal.timeout(6000));
    if(!reply.revoked)throw Error();
  }catch{
    if(warn)throw Error('Разрешение удалено из вкладки. Сервер не подтвердил отзыв. Закройте стенд или дождитесь истечения срока.');
  }
}
function priceRows(rows){
  return table(['Культура','Цена','Условия','Срок действия'],rows.map(r=>[
    `<strong>${esc(r.resource)}</strong><small>${esc(r.period)} · ${esc(r.locator.replace(/^row:/,'строка '))}</small>`,
    `<strong>${esc(r.price)} ${esc(r.unit)}</strong>`,`${esc(r.vat)}<small>${esc(r.basis)}</small>`,
    `С ${esc(date(r.valid_from))}<small>До ${esc(date(r.valid_until))}</small>`]),'price-rows');
}
const priceKeys=['resource','period','price','unit','vat','basis','valid_from','valid_until','locator'];
function checkPrices(rows,approval){
  if(!currentPriceGrant()||approval!==priceGrant||!rows.length||
    !rows.every(r=>r.scope==='campaign'&&r.owner_id===approval.campaign_id&&r.commercial===true&&
      r.document_id===approval.source_id&&r.version===approval.knowledge_version&&
      approval.rows.some(v=>priceKeys.every(k=>v[k]===r[k]))))
    throw Error('Источник цен изменился или срок подтверждения истёк. Проверьте прайс заново.');
}
async function previewPrices(){
  const source_id=S.c.published_source_id;
  if(!source_id||S.c.published_knowledge_version!==S.c.knowledge_version)
    throw Error('Сначала назначьте и опубликуйте актуальный источник цен.');
  const data=await api(campaign('/prices/preview'),'POST',{config_version:S.c.published_version,source_id});
  if(typeof data.token!=='string'||!data.token||!priceContext(data)||!(Date.parse(data.expires_at)>Date.now())||!list(data.rows).length||
      !data.rows.every(r=>priceKeys.every(k=>r[k]!==undefined&&r[k]!==null)))
    throw Error('Нет действующего прайса для этой публикации. Обновите кампанию и проверьте источник.');
  dialog('Проверка прайса',`<p><strong>${esc(S.c.name)}</strong> · ${esc(source_id)} · база знаний ${esc(data.knowledge_version)}</p>
    <p class="hint">Публикация ${esc(data.config_version)} · профиль ${esc(data.manager_version)}. Подтвердите до ${esc(date(data.expires_at))}.</p>
    ${priceRows(data.rows)}
    <p>Разрешение действует только в этой проверке и сбрасывается при выходе. Подтверждение начнёт новый диалог.</p>
    <label class="check"><input type="checkbox" required name="confirm_price"> Разрешаю назвать эти цены и условия в ответе менеджера</label>`,
    'Подтвердить прайс',async form=>{
      if(!form.has('confirm_price')||!priceContext(data)||!(Date.parse(data.expires_at)>Date.now()))
        throw Error('Подтвердите действующий источник заново.');
      const confirmed=await api(campaign('/prices/confirm'),'POST',{token:data.token,confirm:true});
      if(!confirmed.price_approval||!priceContext(confirmed)||!(Date.parse(confirmed.expires_at)>Date.now())||
          list(confirmed.rows).length!==data.rows.length||
          !data.rows.every((row,i)=>priceKeys.every(k=>row[k]===confirmed.rows[i]?.[k])))
        throw Error('Сервер не подтвердил этот прайс. Обновите данные и повторите проверку.');
      priceGrant={...confirmed,rows:data.rows};
      const active=priceGrant;
      priceTimer=setTimeout(()=>{
        if(priceGrant!==active)return;
        forgetPrices();flash('Срок разрешения истёк. Подтвердите действующий прайс заново.');
      },Math.max(0,Date.parse(active.expires_at)-Date.now()));
      S.history=[];$('#conversation').replaceChildren();releasePreview();$('#preview-audio').replaceChildren();
      $('#price-status').innerHTML=priceStatus();
      modal.close();$('#dialogue-form textarea').focus();
    });
}


const stockMode=()=>!S.c?.blocks.dialogue.collect&&S.tree?.studio?.stock===true&&S.c?.template==='rental';
const stockReady=()=>stockMode()&&S.c.stock_ready===true&&!!S.c.stock_catalog_id&&!!S.c.published_version;
function rentalControl(){
  return S.rental?'<p class="hint">Карточка собирается из реплик. Чтобы начать заново, очистите диалог.</p>':
    `<label class="check"><input type="checkbox" id="rental-track"> Вести карточку проката по диалогу</label>
    <p class="hint">Начните с проверки наличия. Для каждой следующей модели разрешите новую проверку.
    Срок аренды назовите в беседе, например укажите модель и число дней.</p>`;
}
function rentalCard(){
  const rental=S.rental;
  if(!rental)return '';
  const items=list(rental.card.items),current=items.find(r=>r.item_id===rental.pending_item_id);
  const values=items.map((item,i)=>{
    const source=rental.sources.find(s=>s.item_id===item.item_id);
    const term=rental.terms[item.item_id],attempts=list(rental.clarifications[item.item_id]);
    return `<article class="rental-item" data-item-id="${esc(item.item_id)}"><div class="row"><strong>${i+1}. ${esc(item.model)}</strong>
      ${pill(source.stock>0?'Было свободно · '+source.stock+' шт.':'Не было в наличии')}</div>
      <p class="hint">Проверено <time class="rental-checked" datetime="${esc(source.checked_at)}">${esc(date(source.checked_at))}</time></p>
      <dl><dt>Срок, дней</dt><dd class="rental-days">${item.days==null?'Не указан':esc(item.days)}</dd>
      <dt>Получение</dt><dd>${item.pickup?esc(date(item.pickup)):'Не указано'}</dd>
      <dt>Неудачных уточнений</dt><dd class="rental-failures">${esc(rental.by_item[item.item_id])}</dd></dl>
      ${term?`<details class="rental-term" data-turn-id="${esc(term.turn_id)}"><summary>Источник срока</summary>
        <p>Вы · <q>${esc(term.quote)}</q></p><small>Реплика ${esc(term.turn_id)}</small></details>`:''}
      ${attempts.length?`<details class="rental-clarifications"><summary>История уточнений · ${attempts.length}</summary>
        ${attempts.map(({question_id,answer_id},index)=>{
          const pair=rental.proofs.get(answer_id);
          return `<div class="rental-pair" data-question-id="${esc(question_id)}" data-answer-id="${esc(answer_id)}">
          <strong>Уточнение ${index+1}</strong>
          <p>Менеджер · <q>${esc(pair.question)}</q></p><small>Вопрос ${esc(question_id)}</small>
          <p>Вы · <q>${esc(pair.answer)}</q></p><small>Ответ ${esc(answer_id)}</small></div>`;
        }).join('')}</details>`:''}
      <details class="rental-stock"><summary>Источник наличия</summary>${details(source)}</details></article>`;
  }).join('');
  return `<div class="row"><h3>Карточка из диалога</h3><span id="rental-stage">${stage(rental.stage)}</span></div>
    <div class="grid">${values}</div>
    ${current?`<p><strong>Уточняется срок</strong> · ${esc(current.model)}</p>`:''}
    ${rental.card.available==null?'<p>Остатки требуют повторной проверки. Для обновления назовите каждую модель и разрешите обращение к складу.</p>':''}
    <p>Доставка · ${rental.card.delivery_needed==null?'Не указано':rental.card.delivery_needed?'Да':'Нет'}.
    ${rental.next_action?'Дальше · '+esc(word(rental.next_action))+'.':''}</p>
    <details><summary>Решение по опубликованным правилам</summary>
      ${details({rule_id:rental.rule_id,urgent:rental.urgent,failure_count:rental.failures})}</details>
    <p class="hint">Учебная карточка. Остатки указаны на момент проверки. Брони и записи в журнале звонков нет. Источники и уточнения видны до очистки диалога или выхода из проверки. Ручная проверка ниже на карточку не влияет.</p>`;
}
function updateRental(rental){
  S.rental=rental;
  if($('#rental-card'))$('#rental-card').innerHTML=rentalCard();
  if($('#rental-control'))$('#rental-control').innerHTML=rentalControl();
}
function acceptRental(rental,text,answer){
  const prior=S.rental,previous=S.history.at(-1),rid=answer.request_id;
  const fail=()=>{throw Error('Источник карточки не соответствует диалогу. Очистите беседу и начните заново.');};
  if(!stockReady()||!rental?.session_id||!Number.isSafeInteger(rental.version)||rental.version<1||
      prior&&(rental.session_id!==prior.session_id||rental.version!==prior.version+1)||
      !Array.isArray(rental.card?.items)||!Array.isArray(rental.sources)||!rental.by_item||
      !rental.terms||!rental.clarifications)fail();
  const ids=new Set(),proofs=new Map();
  for(const item of rental.card.items){
    const id=item.item_id,term=rental.terms[id],old=prior?.terms[id],source=rental.sources.find(s=>s.item_id===id);
    if(!id||ids.has(id)||!item.model||!source||source.model!==item.model||source.catalog_id!==S.c.stock_catalog_id||
       !source.request_id||!source.tool_call_id||!Number.isInteger(source.stock)||source.stock<0||
       !Number.isFinite(Date.parse(source.checked_at))||!Number.isInteger(rental.by_item[id])||rental.by_item[id]<0)fail();
    ids.add(id);
    if(item.days==null){
      if(term||old)fail();
    }else if(!term||!Number.isInteger(item.days)||term.days!==item.days||
             (term.turn_id===rid?term.quote!==text:
              !old||old.turn_id!==term.turn_id||old.quote!==term.quote||old.days!==term.days))fail();
    // В историю модели по-прежнему уходят лишь три пары. На экране до сброса
    // карточки сохраняем только пары, адресованные сервером к конкретной позиции.
    const pairs=list(rental.clarifications[id]);
    if(pairs.length<rental.by_item[id])fail();
    for(const {question_id,answer_id} of pairs){
      let proof=prior?.proofs.get(answer_id);
      if(answer_id===rid&&question_id===previous?.request_id&&prior?.pending_item_id===id)
        proof={id,question_id,question:previous.assistant,answer:text};
      if(!proof||proof.id!==id||proof.question_id!==question_id||proofs.has(answer_id))fail();
      proofs.set(answer_id,proof);
    }
  }
  if(rental.sources.length!==ids.size||prior&&[...prior.proofs.keys()].some(id=>!proofs.has(id)))fail();
  updateRental({...rental,proofs});
}
function stockQuestion(){
  if(!stockMode())return '';
  if(!stockReady())return `<p class="hint" id="stock-status">${S.c.stock_catalog_id?'Опубликуйте кампанию с подключённым складом.':'Для проверки наличия настройте учебный склад на вкладке «Инструменты» и опубликуйте кампанию.'}</p>`;
  return `<div id="stock-status"><label class="check"><input type="checkbox" id="stock-check" name="check_stock">
    Проверить наличие на складе для этой реплики</label>
    <p class="hint">Назовите одну модель из каталога. Остаток проверяется сейчас, без бронирования и обещания выдачи.</p>
    <div id="rental-control">${rentalControl()}</div>
    ${button('stock-journal','Журнал проверок','time','','small flat')}</div>`;
}
function stockReceipt(rows){
  return table(['Модель','Свободно сейчас','Проверено'],rows.map(r=>[
    esc(r.resource),r.stock>0?pill(r.stock+' шт.','green'):pill('Нет в наличии'),esc(date(r.checked_at))]),'stock-facts');
}
function checkStock(rows,authorized){
  if(!authorized||!stockReady()||rows.length!==1||
    !rows.every(r=>r.kind==='stock'&&r.catalog_id===S.c.stock_catalog_id&&r.tool_call_id&&r.request_id&&r.link&&
      Number.isFinite(Date.parse(r.checked_at))&&Number.isInteger(r.stock)&&r.stock>=0&&
      list(S.c.stock_items).some(i=>i.model===r.resource)))
    throw Error('Склад не подтвердил источник и модель для этой кампании. Обновите данные и повторите проверку.');
}
function stockTable(items){
  return table(['Модель','Категория','Единиц при подключении'],items.map(row=>[esc(row.model),esc(row.category),esc(row.stock)]),'stock-items');
}
function stockPanel(){
  if(!stockMode())return '';
  const c=S.c;
  return `<div id="stock-panel">${panel('Учебный склад проката',c.stock_catalog_id?
    `<div class="row">${stockReady()?pill('Опубликован','green'):pill('Ожидает публикации')}
      ${stockReady()?button('stock-journal','Журнал проверок','time','','small'):''}</div>
      ${stockTable(list(c.stock_items))}<p class="hint">${stockReady()?'Откройте «Проверка», разрешите чтение для конкретной реплики и спросите о модели.':
        'Опубликуйте кампанию, чтобы проверять наличие в диалоге.'}</p>`:
    `<p>Задайте модели и начальные остатки. После подтверждения в черновике появятся поле модели и подключение к каталогу.</p>
      <div class="actions">${button('stock-new','Настроить склад','plus','','small')}</div>`,
    'Отдельный локальный каталог этой кампании. Доступно только чтение текущих остатков. Бронирование отключено.')}</div>`;
}
function addStockLine(row={}){
  const area=$('#stock-list');
  if(area.children.length>=100)throw Error('Можно добавить не более 100 моделей.');
  const id=uuid();
  area.insertAdjacentHTML('beforeend',`<article class="stock-line" data-row="${esc(id)}">
    ${input('Модель','model',row.model||'','text','required maxlength="64" autocomplete="off"')}
    ${input('Категория','category',row.category||'','text','required maxlength="64" autocomplete="off"')}
    ${input('Свободно, шт.','stock',row.stock??'','number','required min="0" max="1000000" step="1"')}
    ${remove('stock-remove',id)}</article>`);
  area.lastElementChild.querySelector('input').focus();
}
function stockEditor(items=[{}]){
  if(!stockMode()||S.c.stock_catalog_id)throw Error('Откройте кампанию проката без подключённого склада.');
  if(S.dirty)throw Error('Сохраните изменения кампании перед настройкой склада.');
  dialog('Настройка учебного склада',`<p>Используйте учебные данные. Каждая модель должна иметь своё название. Нулевой остаток допустим.</p>
    <div id="stock-list"></div>${button('stock-add','Добавить модель','plus','','small')}`,
    'Проверить каталог',async(_,form)=>{
      const rows=Array.from(form.querySelectorAll('.stock-line'),el=>({
        model:el.querySelector('[name=model]').value.trim(),category:el.querySelector('[name=category]').value.trim(),
        stock:el.querySelector('[name=stock]').valueAsNumber
      }));
      if(!rows.length||rows.some(r=>!r.model||!r.category||!Number.isInteger(r.stock)||r.stock<0||r.stock>1000000))
        throw Error('Укажите модель, категорию и целое число единиц от 0 до 1 000 000.');
      const preview=await api(campaign('/stock/preview'),'POST',{version:S.c.version,items:rows});
      if(!preview.token||preview.campaign_id!==S.c.id||preview.version!==S.c.version||
         !(Date.parse(preview.expires_at)>Date.now())||list(preview.items).length!==rows.length||
         !rows.every((r,i)=>['model','category','stock'].every(k=>r[k]===preview.items[i]?.[k])))
        throw Error('Каталог не соответствует введённым строкам или версия кампании изменилась.');
      dialog('Подключение склада',`<p>Кампания «${esc(S.c.name)}» · черновик ${esc(preview.version)}</p>
        ${stockTable(preview.items)}
        <p>Проверьте начальные остатки. После подключения потребуется публикация. Зарезервировать технику через проверку нельзя.</p>
        <label class="check"><input name="confirm_stock" type="checkbox" required> Подключить этот каталог для чтения</label>
        <div>${button('stock-edit','Исправить строки','','','small flat')}</div>`,
        'Подключить к черновику',async data=>{
          if(!data.has('confirm_stock')||!(Date.parse(preview.expires_at)>Date.now()))
            throw Error('Повторите проверку и подтвердите подключение каталога.');
          const updated=await api(campaign('/stock/confirm'),'POST',{token:preview.token,confirm:true});
          if(updated.id!==S.c.id||!updated.stock_catalog_id||updated.stock_ready||updated.version<=S.c.version)
            throw Error('Сервер не подтвердил обновление черновика. Обновите кампанию.');
          await sameCampaign('tools');flash('Склад подключён к черновику. Опубликуйте кампанию.');
        });
      $('#dialog [data-act=stock-edit]').onclick=e=>{e.stopPropagation();stockEditor(rows);};
      return false;
    });
  for(const row of items)addStockLine(row);
}
async function stockJournal(){
  if(!stockReady())throw Error('Опубликуйте кампанию со складом.');
  const log=await api(campaign('/stock/journal'));
  if(log.catalog_id!==S.c.stock_catalog_id||log.campaign_id!==S.c.id)
    throw Error('Журнал относится к другому складу.');
  dialog('Журнал проверок склада',`<p>«${esc(S.c.name)}» · ${log.paused?'Работа склада приостановлена':'Локальный каталог'}</p>`+
    (log.requests?.length?table(['Модель','Операция','Ответ','Время'],log.requests.map(r=>[
      esc(r.resource),esc(r.purpose==='dialogue'?'Ответ менеджера':r.purpose==='voice'?'Сверка перед озвучиванием':word(r.kind)),esc(r.status===200?'Получен':r.status),esc(date(r.decided_at||r.received_at||r.finished_at))])):'<p>Проверок пока нет.</p>')+
    '<p class="hint">Перед озвучиванием менеджер повторно проверяет наличие.</p>');
}

const scenarioLabels={role:'Роль менеджера',goal:'Цель разговора',script:'Сценарий разговора',
  objections:'Ответ на возражение',branches:'Ветка разговора'};
const scenarioQuestions={role:'Какая у вас роль?',goal:'Какова цель разговора?',script:'С чего начнём?'};
function scenarioMode(){
  const active=S.rehearsal;
  return `<section id="rehearsal" class="${active?'rehearsing':''}">
    <div class="row"><strong>${active?'Репетиция · публикация '+esc(S.c.published_version):'Проверить настройки сценария'}</strong>
      ${button('rehearsal',active?'Вернуться к диалогу':'Репетиция сценария','','','small',`aria-pressed="${!!active}"`)}</div>
    ${active?`<p class="hint">Выберите вопрос или введите возражение либо условие ветки так, как оно записано в опубликованном сценарии.
      Для другой реплики менеджер использует сценарий разговора. Прайс, склад и внешние действия здесь отключены.</p>
      <div class="actions">${Object.entries(scenarioQuestions).map(([field,text])=>button('scenario-input',text,'',field,'small')).join('')}</div>`:
      '<p class="hint">Узнайте, как роль, цель и правила разговора влияют на ответ. Изменения черновика применяются после публикации.</p>'}
  </section>`;
}
function scenarioSource(turn){
  const source=turn.scenario;
  if(!source)return '';
  return `<details class="scenario-source" data-field="${esc(source.field)}">
    <summary>Источник · ${esc(scenarioLabels[source.field])}</summary>
    ${source.key?`<p>Условие · <b>${esc(source.key)}</b></p>`:''}
    <p>Текст настройки</p><blockquote>${esc(source.source_text)}</blockquote>
    <small>Публикация ${esc(source.config_version)} · Профиль ${esc(source.manager_version)}</small>
    <small>SHA-256 · <code>${esc(source.source_sha256)}</code></small></details>`;
}
async function checkScenario(answer,data){
  const error=()=>{throw Error('Источник ответа не совпал с опубликованной версией. Откройте кампанию заново.');};
  if(answer.manager_version!==data.manager_version||answer.dial!==false||answer.operations?.length!==0||
     answer.references?.length!==0||answer.items?.length!==0)error();
  const source=answer.scenario;
  if(answer.kind==='cancelled'&&!source)return;
  if(answer.kind!=='clarify'||!source||!Object.hasOwn(scenarioLabels,source.field)||
     source.campaign_id!==S.c.id||source.manager_id!==S.c.published_manager_id||
     source.manager_version!==data.manager_version||source.config_version!==data.config_version||
     typeof source.source_text!=='string'||!source.source_text.trim()||
     (['branches','objections'].includes(source.field)?!source.key:source.key!=null))error();
  const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(source.source_text));
  if(Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('')!==source.source_sha256)error();
}
async function switchRehearsal(){
  if(!S.c?.published_manager_version||S.c.published_manager_id!==S.manager.id)
    throw Error('Обновите публикацию и откройте кампанию у назначенного менеджера.');
  if((S.history.length||priceGrant||S.rental||$('#dialogue-form textarea')?.value.trim())&&
    !confirm('При переключении текущие реплики и учебная карточка будут очищены, а доступ к прайсу отозван. Продолжить?'))return;
  if(priceGrant)await revokePrices();
  $('#preview-audio audio')?.pause();
  S.history=[];S.rental=null;S.rehearsal=!S.rehearsal;render();
  $('#rehearsal').scrollIntoView({block:'nearest'});
  $('#dialogue-form textarea').focus({preventScroll:true});
}
function collectionCard(c) {
  if(!c)return '';
  const latest=c.history.map((h,i)=>[h,i]).filter(([h,i])=>!c.history.slice(i+1).some(x=>JSON.stringify(x.address)===JSON.stringify(h.address)));
  return `<section class="entry" id="collection-card"><h3>Карточка разговора · ${esc(c.stage)}</h3>
    ${details(c.card)}${c.pending?'<p>Ожидает устной сверки</p>'+details(c.pending):''}
    ${c.status==='manager_review'?'<p>Требуется проверка менеджера</p>':''}
    ${c.status==='refused'?'<p>Дальнейшие звонки запрещены</p>':''}
    ${c.sources.length?'<h3>Данные из источников</h3>'+details(c.sources):''}
    ${c.selected?'<h3>Выбранный вариант</h3>'+details(c.selected):''}
    <details><summary>История и решение</summary>${details(c.history)}${details(c.decision)}</details>
    ${latest.length&&!['refused','manager_review'].includes(c.status)?select('Исправить значение','correction',[['','Продолжить разговор'],...latest.map(([h,i])=>[String(i),h.address.filter(Boolean).join(' / ')+' · '+h.value])]):''}
    </section>`;
}
function conversation(){
  return S.history.map((turn,i)=>`<article class="turn">
    <p><strong>Вы · </strong>${esc(turn.user)}</p><p><strong>${esc(S.manager.name)} · </strong>${esc(turn.assistant)}</p>
    <small>${esc(turn.model)} · Публикация ${esc(turn.config_version)} · Профиль ${esc(turn.manager_version)}</small>
    ${scenarioSource(turn)}${i===S.history.length-1?collectionCard(turn.collection):''}
    ${S.tree.studio?.tts&&turn.assistant.length<=300&&(!turn.collection?.sources?.length||i===S.history.length-1)&&(!list(turn.references).length||i===S.history.length-1)?button('speak-answer','Прослушать ответ','wave',i,'small') : ''}
    ${list(turn.warnings).length?`<h3>Предупреждения</h3>${details(turn.warnings)}`:''}
    ${list(turn.references).length||list(turn.items).length?`<details><summary>Позиции и источники</summary>${list(turn.references).length?(turn.references[0].kind==='stock'?stockReceipt(turn.references):priceRows(turn.references)):''}${details(turn.items)}${details(turn.references)}</details>`:''}
    </article>`).join('');
}
function dialoguePanel(){
  const studio=S.tree.studio||{};
  if(!studio.llm&&!studio.asr)return panel('Проверка диалога','<p>Сервер запущен без локальных голосовых моделей. Здесь можно проверить правила карточки. Для диалога откройте стенд с подключёнными моделями.</p>');
  const audio=studio.asr?`<div class="actions"><label class="filebutton">${icon('wave')} Распознать WAV
    <input type="file" id="studio-wav" accept=".wav,audio/wav"></label><span class="hint">Выберите учебный WAV без личных данных. Один канал, PCM 16 бит, до 30 с.</span></div>`:'';
  const ask=studio.llm?`<form id="dialogue-form">${box('Ваша реплика','<textarea name="text" rows="2" required maxlength="512"></textarea>')}${S.rehearsal?'':stockQuestion()}
    <div class="actions"><button type="submit" class="primary">Отправить реплику</button>
    ${button('cancel-dialogue','Отменить ответ','close','','danger','hidden')}
    ${button('clear-history','Очистить диалог','','','flat')}</div></form>`:'<p>Модель диалога не подключена.</p>';
  return panel('Проверка диалога',`<div class="studio">
    <p class="hint">Введите реплику${studio.asr?' или распознайте запись WAV':''}. ${studio.tts?'Под ответом появится кнопка «Прослушать ответ».':'Синтез речи отключён.'}</p>
    ${studio.llm?scenarioMode():''}
    <div id="price-status" aria-live="polite">${S.rehearsal?'':priceStatus()}</div>
    ${S.c.blocks.dialogue.collect?'<p class="hint">Начните со слова «Здравствуйте». Ответьте на вопрос или выберите поле карточки для исправления. Для новой строки ответьте «да», для завершения таблицы — «нет».</p>':''}
    <div id="conversation" aria-live="polite">${conversation()}</div>
    ${!S.rehearsal&&stockReady()?'<section id="rental-card" aria-live="polite">'+rentalCard()+'</section>':''}${audio}
    <div id="recognized"></div>${ask}<div role="status" id="studio-status"></div><div id="preview-audio"></div></div>`,
    'Локальный режим без звонков. Модели работают на сервере стенда по опубликованной версии кампании. В диалоге остаются три последние пары реплик.');
}
async function studioTask(message, fn){
  const status=$('#studio-status');
  const controls=[...root.querySelectorAll('.studio :is(button,input,textarea):not([data-act=cancel-dialogue]):enabled')];
  for(const el of controls)el.disabled=true;
  status.textContent=message;
  try {await fn();}
  finally{
    status.textContent='';
    for(const el of controls)el.disabled=false;
  }
}
async function previewVoice(text,turn){
  if(S.dirty&&!turn)throw Error('Сохраните профиль перед прослушиванием.');
  const priced=list(turn?.references),approval=priceGrant,stock=priced[0]?.kind==='stock';
  if(stock)checkStock(priced,turn===S.history.at(-1));
  else if(priced.length)checkPrices(priced,approval);
  if(!priced.length&&text.length>300)throw Error('Можно озвучить до 300 символов за раз.');
  await studioTask('Идёт синтез речи…',async()=>{
    releasePreview(); $('#preview-audio').replaceChildren();
    const context=turn?{campaign_id:S.c.id,config_version:turn.config_version,manager_version:turn.manager_version}:{};
    let result;
    if(turn?.collection?.sources?.length){
      result=await api(campaign('/collection/voice'),'POST',{request_id:turn.request_id,collection_id:turn.collection.session_id,
          collection_version:turn.collection.version,config_version:turn.config_version},true,AbortSignal.timeout(60000));
    }else if(stock){
      result=await api(campaign('/stock/voice'),'POST',{request_id:turn.request_id},true,AbortSignal.timeout(60000));
      checkStock(priced,turn===S.history.at(-1));
    }else if(priced.length){
      try{
        result=await api(campaign('/prices/voice'),'POST',{price_approval:approval.price_approval,request_id:turn.request_id},true,AbortSignal.timeout(60000));
        checkPrices(priced,approval);
      }catch(error){await revokePrices(false);throw error;}
    }else{
      result=await api('/managers/'+enc(S.manager.id)+'/voice','POST',
        {version:S.manager.version,...context,...(text?{text}:{})},true,AbortSignal.timeout(60000));
    }
    if(!result.type.startsWith('audio/')||result.size<=44)throw Error('Сервер не вернул звуковую запись.');
    const player=document.createElement('audio');
    voiceURL=URL.createObjectURL(result);
    player.src=voiceURL;player.controls=true;player.setAttribute('aria-label','Прослушать голос менеджера');
    player.onerror=()=>report(Error('Этот аудиофайл не удалось воспроизвести.'));
    $('#preview-audio').append(player);
    try{await player.play();}catch{player.focus();}
  });
}
async function transcribe(file){
  if(file.size>3000000||file.size<45)throw Error('Выберите WAV длительностью до 30 секунд и размером не более 3 МБ.');
  await studioTask('Идёт распознавание…',async()=>{
    const bytes=new Uint8Array(await file.arrayBuffer());
    if(String.fromCharCode(...bytes.slice(0,4))!=='RIFF'||String.fromCharCode(...bytes.slice(8,12))!=='WAVE')
      throw Error('Нужен файл WAV, PCM 16 бит, моно.');
    let wav='';
    for(let i=0;i<bytes.length;i+=0x6000)wav+=btoa(String.fromCharCode(...bytes.subarray(i,i+0x6000)));
    const result=await api(campaign('/transcribe'),'POST',{wav},false,AbortSignal.timeout(60000));
    if(!result.text?.trim())throw Error('Речь не распознана.');
$('#recognized').innerHTML=`<p><strong>${esc(result.model)}</strong> · ${esc(result.text)}</p>`+
      (result.review_required?`<div class="entry"><p>Исходная расшифровка · ${esc(result.raw_text)}</p>
        <p>Проверьте исправления по словарю и при необходимости отредактируйте реплику.</p>
        ${list(result.normalizations).map(edit=>`<p>${esc(edit.original)} → ${esc(edit.normalized)}</p>`).join('')}
        <label class="check"><input type="checkbox" id="accept-transcript"> Подтверждаю текст для отправки</label></div>`:'');
    const field=$('#dialogue-form textarea');
    if(field&&(!field.value.trim()||confirm('Заменить введённый текст распознанной репликой?'))){
      if(result.text.length<=512)field.value=result.text;
      else flash('Реплика длиннее 512 символов. Выберите фрагмент для диалога.');
    }
  });
}
async function sendTurn(text){
  if(!text.trim())throw Error('Введите реплику для менеджера.');
  const review=$('#accept-transcript');
  if(review&&!review.checked){review.focus();throw Error('Проверьте расшифровку и подтвердите отправляемый текст.');}
  if(priceGrant&&!currentPriceGrant()){
    await revokePrices(false);throw Error('Срок разрешения истёк. Проверьте прайс заново.');
  }
  const approval=priceGrant;
  const checkStockNow=stockReady()&&$('#stock-check')?.checked===true;
  const track=stockReady()&&$('#rental-track')?.checked===true;
  if(track&&!checkStockNow)throw Error('Для начала карточки разрешите проверку склада для этой реплики.');
  if(S.rehearsal&&(approval||checkStockNow||track||S.rental))throw Error('Завершите проверку справочных данных.');
  if(approval||stockMode()||S.rehearsal){$('#preview-audio audio')?.pause();releasePreview();$('#preview-audio').replaceChildren();}
  const request_id=uuid(),turn=currentTurn={request_id,discard:false,controller:new AbortController()};
  const cancel=$('[data-act=cancel-dialogue]');
  cancel.hidden=false;cancel.disabled=false;
  const record=S.history.at(-1)?.collection, change=$('#collection-card select[name=correction]')?.value;
  const data={text:text.trim(),config_version:record?.config_version??S.c.published_version,request_id,
    ...(record?{collection_id:record.session_id,collection_version:record.version}:{}),
    ...(change?{correction:record.history[Number(change)].address}:{}),
    ...(S.rehearsal?{rehearsal:true,manager_version:S.c.published_manager_version}:{}),
    ...(approval?{price_approval:approval.price_approval}:{}),...(checkStockNow?{check_stock:true}:{}),
    ...(S.rental?{rental_session:S.rental.session_id,rental_version:S.rental.version}:track?{rental_session:'new'}:{}),
    history:record?[]:S.history.slice(-3).map(({user,assistant})=>({user,assistant}))};
  try{
    await studioTask('Менеджер готовит ответ…',async()=>{
      const answer=await api(campaign('/dialogue'),'POST',data,false,
        AbortSignal.any([turn.controller.signal,AbortSignal.timeout(60000)]));
      if(turn.discard)return;
      if(answer.request_id!==request_id||answer.config_version!==data.config_version||!answer.text?.trim())
        throw Error('Ответ не соответствует текущему запросу и версии публикации.');
      if(data.rehearsal)await checkScenario(answer,data);
      else if(answer.scenario)throw Error('Выберите режим репетиции сценария.');
      if(turn.discard)return;
      if(approval&&(!currentPriceGrant()||approval!==priceGrant))throw Error('Разрешение на цены истекло. Проверьте прайс заново.');
      if(list(answer.references).length){
        if(answer.references[0].kind==='stock')checkStock(answer.references,checkStockNow&&answer.kind==='read');
        else checkPrices(answer.references,approval);
      }
      if(approval&&answer.kind==='cancelled')await revokePrices(false);
      if(data.rental_session){
        if(answer.kind==='cancelled')updateRental(null);
        else if(data.rental_session==='new'&&!answer.rental&&!answer.references?.length)updateRental(null);
        else acceptRental(answer.rental,data.text,answer);
      }
      S.history=[...S.history,{...answer,user:data.text,assistant:answer.text}].slice(-3);
      $('#conversation').innerHTML=conversation();
      $('#dialogue-form').reset();
      $('#recognized').replaceChildren();releasePreview();$('#preview-audio').replaceChildren();
    });
  }catch(error){if(approval)await revokePrices(false);if(!turn.discard)throw error;}
  finally{
    currentTurn=null;
    cancel.hidden=true;
    $('#dialogue-form textarea').focus();
  }
}
async function cancelTurn(){
  const turn=currentTurn;
  if(!turn||turn.discard)return;
  turn.discard=true;
  $('[data-act=cancel-dialogue]').disabled=true;
  try {
    const reply=await api(campaign('/dialogue/cancel'),'POST',{request_id:turn.request_id},false,AbortSignal.timeout(5000));
    if(reply.request_id!==turn.request_id)throw Error('Отмена не подтверждена сервером.');
    flash(reply.cancelled?'Ответ отменён':'Запрос завершился. Ответ удалён.');
  }catch{report(Error('Ответ скрыт. Сервер не подтвердил отмену вычисления.'));}
  finally{turn.controller.abort();updateRental(null);await revokePrices(false);}
}
function flash(text){
  const n=$('#toast');n.hidden=false;n.textContent=text; clearTimeout(timer);
  timer=setTimeout(()=>{n.hidden=true;},3900);
}
function report(err) {
  const where=modal.open?$('#dialog-error'):notice;
  where.hidden=false;
  where.textContent=[err.path,err.message||'Не удалось выполнить действие'].filter(Boolean).join(' · ');
  const path=String(err.path || '').replace(/\[(\d+)\]/g,'.$1');
  const el=path && [...document.querySelectorAll('[data-bind]')].find(x=>x.dataset.bind.endsWith('.'+path));
  if(el&&!modal.open){el.setAttribute('aria-invalid','true');el.focus();}
  else where.scrollIntoView({block:'nearest'});
  if(!S.tree)root.innerHTML=empty('Нет связи с приложением','Проверьте доступ к серверу и повторите загрузку.',button('refresh','Повторить','refresh'));
}
async function task(fn) {
  if(busy)return;
  busy=true;wipeErrors();document.body.setAttribute('aria-busy','true');
  try{await fn();}catch(err){report(err);}finally{busy=false;document.body.removeAttribute('aria-busy');}
}
async function api(path,method='GET',body,blob=false,signal) {
  const headers={Accept:blob?'*/*':'application/json'};
  if(method!=='GET') {
    if(!S.tree?.csrf)throw Error('Не получен ключ сессии. Обновите страницу.');
    headers['X-CSRF-Token']=S.tree.csrf;headers['Content-Type']='application/json';
    if(/\/(?:dialogue(?:\/cancel)?|prices\/(?:preview|confirm|revoke|voice)|stock\/voice)$/.test(path))
      headers['X-Studio-Session']=studioSession;
  }
  let response;
  try {response=await fetch('/api'+path,{method,headers,signal,credentials:'same-origin',mode:'same-origin',
      cache:'no-store',redirect:'error',body:body===undefined?undefined:JSON.stringify(body)});}
  catch{if(signal?.aborted)throw Error('Превышено время ожидания. Сервер не подтвердил завершение операции.');
    if(body?.command_id&&/^\/managers(?:\/[^/]+\/campaigns)?$/.test(path))
      throw Error('Нет подтверждения от сервера. Повторите создание в этой же форме, чтобы не создавать копию.');
    throw Error(method==='GET'?'Сервер недоступен. Повторите загрузку.':'Сервер не подтвердил операцию. Обновите данные перед повтором.');}
  if(!response.ok){
    let detail;
    try{detail=(await response.json()).detail;}catch{detail=null;}
    const err=Error(detail?.message || (typeof detail==='string'?detail:'Ошибка запроса')+
      ' ('+response.status+')');
    err.path=detail?.path;
    if(response.status===409)err.message+=' Обновите данные, чтобы увидеть актуальную версию.';
    throw err;
  }
  return blob?response.blob():response.status===204?null:response.json();
}
function uuid(){
  if(crypto.randomUUID)return crypto.randomUUID();
  const b=crypto.getRandomValues(new Uint8Array(16));
  b[6]=b[6]&15|64;b[8]=b[8]&63|128;
  return Array.from(b,(v,i)=>[4,6,8,10].includes(i)?'-'+v.toString(16).padStart(2,'0'):v.toString(16).padStart(2,'0')).join('');
}
function dialog(title,content,submit,handler) {
  modal.innerHTML=`<form id="modal-form"><div class="row"><h2 id="dialog-title">${esc(title)}</h2>
      ${button('close','','close','','flat icon','aria-label="Закрыть"')}</div>
    <div id="dialog-error" role="alert"></div>${content}
    <footer>${button('close',submit?'Отмена':'Закрыть')}${submit?`<button class="primary" type="submit">${esc(submit)}</button>`:''}</footer></form>`;
  if(!modal.open)modal.showModal();
  modal.scrollTop=0;
  $('#modal-form').onsubmit=event=>{
    event.preventDefault();
    task(async()=>{
      const form=event.currentTarget;
      const result=await handler(new FormData(form),form);
      if(result!==false && form=== $('#modal-form'))modal.close();
    });
  };
}
function markDirty(kind) {
  S.dirty=kind;
  const flag=$('#dirty');
  if(flag)flag.hidden=false;
}
const canLeave=()=>!S.dirty||confirm('Сбросить несохранённые изменения?');
const formButtons=()=>`<div class="actions"><span id="dirty" class="dirty" ${S.dirty?'':'hidden'}>Не сохранено</span>
  ${button('save','Сохранить','save','','secondary')}${S.c&&S.tab!=='profile'?button('publish','Опубликовать','check','','primary'):''}</div>`;
function renderTree() {
  const sidebar=$('#sidebar'), managers=S.tree.managers;
  sidebar.innerHTML=`<div class="row"><h2>Менеджеры</h2>${button('new-manager','','plus','','icon','aria-label="Добавить менеджера" title="Добавить менеджера"')}</div>
    ${managers.length?`<div class="roster">${managers.map(m=>`<section>
      ${button('manager',m.name,'team',m.id,'branch '+(S.manager?.id===m.id?'open':''))}
      ${m.usage?`<div class="usage">Занято ${esc(m.usage.used)} из ${esc(m.usage.limit??'∞')} · ${esc(word(m.usage.decision))}</div>`:''}
      <div class="children">${m.campaigns.map(c=>button('campaign',c.name,'',c.id,'leaf '+(c.id===S.c?.id?'chosen':''))).join('')}
        ${button('new-campaign','Новая кампания','plus',m.id,'flat small')}</div></section>`).join('')}</div>${button('templates','Шаблоны','file','','small flat template-link')}`:
    '<p class="hint">Здесь появятся менеджеры и их кампании.</p>'}`;
}
function render(){
  $('#toast').hidden=true;
  releasePreview();
  if(priceGrant&&!currentPriceGrant())void revokePrices(false);
  if(S.page!==0||S.tab!=='simulate'){S.history=[];S.rental=null;S.rehearsal=false;}
  if(S.page!==3||S.tab!=='training'){S.session=null;S.trainings=[];}
  const p=pages[S.page];
  document.title=(S.c?.name||p[1])+' · Agrobot';
  const url=new URL(location.href);
  url.searchParams.set('screen',String(S.page+1));
  for (const [k,v] of [['campaign',S.c?.id],['manager',S.manager?.id]]) {
    if(v)url.searchParams.set(k,v);else url.searchParams.delete(k);
  }
  history.replaceState(null,'',url);
  $('#nav').innerHTML=pages.map(([glyph,title],i)=>
    `<button type="button" data-act="page" data-id="${i}" aria-label="${esc(title)}" ${i===S.page?'aria-current="page"':''}>
    ${icon(glyph)}<span class="full-title">${esc(title)}</span><span class="brief-title">${['Кампании','Очередь','Воронка','Журнал'][i]}</span></button>`).join('');
  $('#shell').classList.toggle('first',!S.tree.managers.length);
  renderTree();
  if(!S.tree.managers.length) {
    root.innerHTML=`<section class="welcome"><div><div class="kicker">Голосовые кампании</div><h1>Создайте первого<br>ИИ-менеджера</h1>
      <p>Настройте голос, добавьте сценарий и подготовьте базу контактов для первой кампании.</p>
      <div class="actions">${button('new-manager','Создать менеджера','plus','','primary large')}${button('templates','Шаблоны','file','','flat')}</div></div>
      <svg viewBox="0 0 460 260" aria-hidden="true"><use href="#fields"/></svg></section>
      <section class="guide">${[['team','Определите роль','Выберите отрасль и представление менеджера.'],['file','Составьте сценарий','Задайте вопросы, поля карточки и правила.'],['phone','Подготовьте очередь','Проверьте контакты и расписание перед запуском.']].map(([g,title,t])=>`<div>${icon(g)}<h3>${title}</h3><p>${t}</p></div>`).join('')}</section>`;
    return;
  }
  const main=S.c||S.manager;
  const info=S.c?`${esc(S.manager.name)} <span> / </span> ${esc(tpl(S.c.template))}`:'Профиль ИИ-менеджера';
  const heading=`<div class="heading"><div><div class="kicker">${info}</div><h1>${esc(main.name)}</h1>
      <div class="meta">${S.c?pill(S.c.published_version?`Опубликовано · ${S.c.published_version}`:'Не опубликовано',S.c.published_version?'green':''):''}
      ${pill(S.c?'Черновик · '+S.c.version:'Профиль · '+S.manager.version)}</div></div>
      ${S.page===0 || (S.page===1&&S.c&&S.tab==='delivery') ? formButtons():button('refresh','Обновить','refresh')}</div>`;
  root.innerHTML=heading+`<h2 class="sr">${esc(p[2]||p[1])}</h2>`+
    (!S.c&&S.page!==0?empty('Выберите кампанию','Откройте её в списке менеджеров или создайте новую.',
    button('new-campaign','Создать кампанию','plus',S.manager.id,'primary')):[configuration,queueView,resultsView,journal][S.page]());
}


const edits=[['dialogue','Сценарий'],['schema','Поля карточки'],['knowledge','База знаний'],
  ['funnel','Правила'],['tools','Инструменты'],['simulate','Проверка']];
const scalar=[['string','Текст'],['number','Число'],['boolean','Да или нет'],['enum','Список'],['datetime','Дата и время']];
const fieldTypes=[...scalar,['array<object>','Таблица позиций']];
const actions=['complete','retry','manager_review','callback_evening','schedule_date'].map(x=>[x,word(x)]);
const opNames={eq:'Равно',is_null:'Не заполнено',any_null:'Пусто хотя бы в одной строке',empty_array:'Нет позиций'};
function pairsView(path,title,left,right) {
  const values=S.pairs[path]??=[];
  return panel(title,values.map(([k,v],i)=>`<div class="pair">
    ${input(left,'key',k,'text',`data-pair="${esc(path)}" data-index="${i}" data-column="0"`)}
    ${box(right,`<textarea rows="2" data-pair="${esc(path)}" data-index="${i}" data-column="1">${esc(v)}</textarea>`)}
    ${remove('remove-pair',path+':'+i)}</div>`).join('') || '<p class="muted">Нет записей</p>',
    '',button('add-pair','Добавить','plus',path,'small'));
}
function initPairs() {
  S.pairs={};
  if(!S.c)return;
  for(const key of ['branches','objections'])S.pairs['c.blocks.dialogue.'+key]=Object.entries(S.c.blocks.dialogue[key]||{});
  S.c.blocks.actions.tools.forEach((t,i)=>{
    if(!('id' in t))return;
    for(const key of pairKeys(t))S.pairs[`c.blocks.actions.tools.${i}.${key}`]=Object.entries(get(`c.blocks.actions.tools.${i}.${key}`)||{});
  });
}
function applyPairs(){
  for(const [path,entries] of Object.entries(S.pairs)) {
    const rows=entries.map(([key,v])=>[key.trim(),v.trim()]);
    if(rows.some(r=>!r[0]||!r[1])||new Set(rows.map(r=>r[0])).size!==rows.length)
      throw Error('Заполните обе колонки и уберите повторяющиеся ключи в разделе «'+({branches:'Ветки разговора',objections:'Возражения',params:'Параметры',result_paths:'Пути ответа'})[path.split('.').at(-1)]+'».');
    set(path,Object.fromEntries(rows));
  }
}
function checks(path,values){
  return `<div class="checks">${values.map(v=>`<label class="check"><input type="checkbox" data-array="${esc(path)}" value="${esc(v)}" ${get(path).includes(v)?'checked':''}> ${esc(path==='p.skills'?word(v):v)}</label>`).join('')||'Нет доступных значений'}</div>`;
}
function configuration(){
  if(!S.c) return `<div class="callout row"><div><strong>Кампании менеджера</strong>
    <p>${S.manager.campaigns.length?`Создано кампаний: ${S.manager.campaigns.length}`:'Создайте кампанию, чтобы настроить диалог и импортировать контакты.'}</p></div>
    ${button('new-campaign','Создать кампанию','plus',S.manager.id,'primary')}</div>`+
    panel('Представление',grid(field('p.identity.name','Имя')+field('p.identity.organization','Организация')+
      field('p.identity.position','Должность')+field('p.role','Роль')+field('p.instructions','Базовые инструкции','area',[],'','wide')),
      'Общие настройки действуют во всех кампаниях этого менеджера после публикации.')+
    panel('Голос и речь',grid(voiceField()+field('p.language','Язык')+field('p.style','Стиль')+
      field('p.pace','Темп')+field('p.pronunciation','Произношение','area',[],'','wide'))+profileVoice())+
    panel('Общие знания и права',field('p.knowledge_base','База знаний','area')+'<h3>Навыки</h3>'+checks('p.skills',S.tree.skills)+
      '<h3>Разрешённые номера</h3>'+checks('p.dids',S.tree.dids)+grid(field('p.default_did','Исходящий номер','select',S.p.dids)+
      field('p.timezone','Часовой пояс')+field('p.limit','Параллельных звонков','number',[],'min="1" step="1"'),'three'));
  const d='c.blocks.dialogue.';
  const views={
    dialogue:()=> panel('Задача кампании',grid(field('c.name','Название кампании')+field(d+'role','Роль менеджера')+
      field(d+'goal','Цель разговора','area',[],'','wide')+field(d+'script','Сценарий разговора','area',[],'','wide')+
      field(d+'knowledge_base','Справка для этой кампании','area',[],'','wide')+
      field(d+'collect','Вести диалог по полям карточки','check',[],S.c.template==='blank'?'disabled':'')+
      '<p class="hint">В этом режиме менеджер задаёт вопросы по порядку полей. Проверка справочников доступна по разрешённым инструментам чтения.</p>'+
      (S.c.template==='agro'?field(d+'source_id','Название источника цен в базе знаний','text',[],'required')+
        '<p class="hint">Укажите точное название коммерческого CSV. После сохранения базы и публикации кампании откройте «Проверка» и подтвердите прайс.</p>':'')),
      `Профиль ${S.manager.name} · версия ${S.c.manager_version} · голос ${S.p.voice}`,
      '<div class="profile-group">'+button('manager','Открыть профиль','team',S.manager.id,'flat small')+
        button('reassign','Сменить менеджера','','','small')+'</div>')+
      ((list(S.c.previous_versions).length||S.c.template==='agro')?panel('Версии и перенос',
        '<div class="actions">'+list(S.c.previous_versions).map(v=>button('restore-draft','Версия '+v,'',v,'small')).join('')+
        (S.c.template==='agro'?button('restore-draft','Обновить старую схему Агро','','agro-migration','small'):'')+'</div>',
        'Создаётся черновик с прежними настройками кампании и её справочниками. Профиль, права и текущие разговоры сохраняются. Для применения потребуется публикация.'):'')+
      pairsView(d+'branches','Ветки разговора','Условие','Что сказать')+pairsView(d+'objections','Возражения','Возражение','Ответ'),
    schema:()=>panel('Структура карточки',schemaFields('c.blocks.schema.fields'),
      'Каждому полю можно задать независимые требования. Ключ связывает поле с правилами. Для нескольких позиций выберите «Таблица позиций».',
      button('add-field','Добавить поле','plus','c.blocks.schema.fields','small')),
    funnel:rulesView, knowledge:knowledgeView, tools:toolsView, simulate:simulateView
  };
  return tabs(edits,S.tab,'tab') + views[S.tab]();
}
function speechFields(p,f) {
  const spoken=f.confirmation?f.confirmation==='spoken':['number','datetime'].includes(f.type);
  return `<details class="speech-settings"><summary>Вопрос и устная сверка</summary>${grid(
    field(p+'.question','Вопрос менеджера','text',[],'placeholder="По умолчанию используется подпись поля"','wide')+
    field(p+'.confirmation','Сверка ответа','select',[['','По типу поля'],['spoken','Повторить и дождаться ответа'],['none','Без повтора']])+
    (f.type==='number'?field(p+'.unit_aliases','Варианты единицы через запятую','list'):'')+
    (f.type==='string'?field(p+'.branch_values','Допустимые значения для ветвления','list'):'')+
    (spoken?field(p+'.readback','Текст сверки','text',[],'placeholder="{label} {value} {unit}, верно?"','wide'):'')
  )}<p class="hint">В тексте сверки используйте {value}, {label}, {unit} и ключи полей той же строки в фигурных скобках. Для числа с единицей собеседник должен произнести её.</p></details>`;
}
function schemaFields(path,child=false) {
  return get(path).map((f,i)=>{
    const p=`${path}.${i}`, table=f.type==='array<object>';
    return `<article class="entry"><div class="row"><strong class="ordinal">${child?'Колонка':'Поле'} ${i+1}</strong>
      ${remove('delete-field',p)}</div>${grid(field(p+'.label','Подпись')+field(p+'.key','Ключ')+
      field(p+'.type','Тип','select',child?scalar:fieldTypes)+(table?'':field(p+'.unit','Единица измерения')))} 
      ${f.type==='enum'?field(p+'.options','Варианты через запятую','list'):''}${table?'':speechFields(p,f)}
      <div class="checks">${field(p+'.required_before_call','До звонка','check')+
      field(p+'.ask_in_call','Выяснить в разговоре','check')+field(p+'.required_for_completion','Для полного результата','check')}</div>
      ${table?`<div class="nested">${schemaFields(p+'.fields',true)}${button('add-field','Добавить колонку','plus',p+'.fields','small')}</div>`:''}</article>`;
  }).join('')||'<p class="muted">Полей пока нет</p>';
}
function allFields(){
  return S.c.blocks.schema.fields.flatMap(f=>[[f.key,f],...list(f.fields).map(c=>[f.key+'.'+c.key,c])]);
}
function ops(key){
  const field=allFields().find(x=>x[0]===key)?.[1];
  return key.includes('.')?['any_null']:field?.type==='array<object>'?['empty_array']:['eq','is_null'];
}
function conditionValue(p,rule){
  const f=allFields().find(x=>x[0]===rule.when.field)?.[1];
  if(rule.when.op!=='eq')return '';
  const choices=f?.type==='boolean'?[['true','Да'],['false','Нет']]:f?.options;
  return field(p+'.when.value','Значение',choices?'select':f?.type==='number'?'number':'text',
    choices||[],f?.type==='number'?'step="any"':f?.type==='datetime'?'placeholder="Дата и время с зоной"':'');
}
function rulesView(){
  const p='c.blocks.funnel.',f=S.c.blocks.funnel;
  const section=(key,title,target)=>panel(title,list(f[key]).map((rule,i)=>{
    const base=p+key+'.'+i;
    return `<article class="entry"><div class="row">${field(base+'.rule_id','Код правила')}${remove('remove',base)}</div>
      ${grid(field(base+'.when.field','Поле','select',allFields().map(([k,v])=>[k,(v.label||k)+' · '+k]))+
      field(base+'.when.op','Условие','select',ops(rule.when.field).map(k=>[k,opNames[k]]))+conditionValue(base,rule)+
      field(base+'.'+target,target==='stage'?'Перейти на этап':'Следующее действие','select',target==='stage'?f.stages:actions))}
      </article>`;
  }).join('')||'<p class="muted">Условия не заданы</p>','',button('add-rule','Добавить правило','plus',key,'small'));
  const routes=f.refusal_routes||{};
  return panel('Этапы воронки',f.stages.map((name,i)=>`<div class="row compact">
      ${field(p+'stages.'+i,`Этап ${i+1}`)}<div class="actions">
      ${i?button('move-stage','Выше','',i,'small'):''}${remove('remove',p+'stages.'+i)}</div></div>`).join(''),
      'Правила применяются в указанном порядке.',add('add-stage','Добавить этап'))+
    section('rules','Переходы между этапами','stage')+section('triggers','Отложенные действия','next_action')+
    panel('Маршруты отказа',grid(Object.entries(routes).map(([k,r])=>
      `<div><h3>${esc(word(k))}</h3><p>${esc(r.scope==='owner'?'Запрет для всего владельца':'Только для этой кампании')}</p>`+
      field(p+'refusal_routes.'+k+'.rule_id','Правило')+(k==='non_target'?field(p+'refusal_routes.non_target.stage','Этап','select',f.stages):'')+'</div>').join(''))+
      field(p+'busy_rule_id','Правило при занятости','select',[['','Сохранить текущий этап'],...list(f.rules).filter(r=>r.when.op==='eq').map(r=>r.rule_id)])+
      field(p+'positions_field','Таблица позиций','select',[['','Не выбрана'],...S.c.blocks.schema.fields.filter(x=>x.type==='array<object>').map(x=>x.key)])+
      (!Object.keys(routes).length?'<p>Маршруты не заданы.</p>':''));
}
function pairKeys(t){
  return [...(t.kind==='knowledge'?[]:['params','result_paths']),...(t.lookup?['lookup.match','lookup.speak','lookup.types']:[])];
}
function lookupView(t,p,i) {
  if(t.mode!=='read')return '';
  if(!t.lookup)return button('lookup-on','Настроить поиск по полям','plus',i,'small');
  const scope=p+'.lookup.';
  return panel('Поиск по составному ключу',
    (t.kind==='knowledge'?field(scope+'source_id','Название коммерческого CSV в базе знаний'):button('lookup-off','Отключить сопоставление','',i,'flat small'))+
    field(scope+'table','Таблица входных данных','select',[['','Поля карточки'],...S.c.blocks.schema.fields.filter(f=>f.type==='array<object>').map(f=>[f.key,f.label||f.key])])+
    (t.lookup.table?field(scope+'columns','Ключи входов из каждой строки через запятую','list'):'')+
    pairsView(scope+'match','Как найти строку','Ключ входного поля','Колонка в источнике')+
    pairsView(scope+'speak','Что разрешено произнести','Колонка в источнике','Подпись и единица')+
    pairsView(scope+'types','Типы озвучиваемых значений','Колонка в источнике','string, number, boolean или datetime')+
    field(scope+'option_id','Колонка с ID варианта (для нескольких результатов)')+
    (t.lookup.time?grid(field(scope+'time.date','Ключ даты')+field(scope+'time.timezone','Ключ часового пояса')+
     field(scope+'time.start','Колонка начала интервала'))+button('time-off','Убрать расписание','',i,'flat small'):
     button('time-on','Проверять дату и часовой пояс','plus',i,'small')),
    'Используются все указанные ключи. Для одиночного результата неоднозначная выдача требует уточнения.');
}
function toolsView(){
  return stockPanel()+panel('Интеграции',S.c.blocks.actions.tools.map((t,i)=>{
    const p='c.blocks.actions.tools.'+i, write=t.mode==='write';
    if(t.kind==='knowledge')return `<article class="entry"><div class="row"><h3>Чтение справочника</h3>${remove('delete-tool',i)}</div>`+
      grid(field(p+'.id','Код инструмента')+field(p+'.skill','Навык менеджера','select',S.p.skills.map(k=>[k,word(k)]))+
        field(p+'.inputs','Входные ключи через запятую','list'))+lookupView(t,p,i)+'</article>';
    if(stockMode()&&S.c.stock_catalog_id&&t.id==='stock_read')return '<article class="entry"><h3>Проверка наличия</h3><p>Локальный каталог · REST · только чтение. Перед озвучиванием менеджер повторно сверяет остаток.</p></article>';
    if(!('id' in t))return `<article class="entry"><div class="row"><div><h3>Навык · ${esc(word(t.skill))}</h3>
      <p>Доступ разрешён в профиле. Адрес REST API не настроен.</p></div>${remove('delete-tool',i)}</div></article>`;
    return `<article class="entry"><div class="row"><h3>${esc(t.id||'Новый инструмент')}</h3>${remove('delete-tool',i)}</div>`+
      grid(field(p+'.id','Код инструмента')+field(p+'.skill','Навык менеджера','select',S.p.skills.map(k=>[k,word(k)]))+
      field(p+'.kind','Протокол','select',[['rest','REST API'],['webhook','Webhook']])+
      field(p+'.mode','Действие','select',[['read','Чтение'],['write','Запись']])+
      field(p+'.method','Метод','select',write?['POST','PUT','PATCH','DELETE']:['GET','HEAD','POST'])+
      field(p+'.url','Адрес','url',[],'placeholder="https://"')+
      field(p+'.secret_ref','Имя секрета в хранилище')+field(p+'.inputs','Входные ключи через запятую','list')+
      field(p+'.success_status','Статус успеха')+
      field(p+'.retry_policy','Повтор','select',[['none','Без повтора'],write?['same_key','Тот же ключ']:['bounded','Ограниченный']])+
      field(p+'.conflict_policy','Конфликт','select',[['stop','Остановить'],['reconfirm','Запросить согласие повторно']])+
      (write?field(p+'.idempotency_header','Заголовок ключа повтора'):'')+
      field(p+'.consent_required','Требуется согласие','check',[],write?'disabled':''))+
      pairsView(p+'.params','Параметры запроса','Параметр','Ключ входных данных')+
      pairsView(p+'.result_paths','Пути ответа','Поле','Путь через точку')+
      lookupView(t,p,i)+(t.verification?`<details><summary>Сверка записей</summary>${details(t.verification)}</details>`:'')+'</article>';
  }).join('')||empty('Нет подключённых инструментов','Добавьте REST API или Webhook.'),
  'Вводите только ссылку на секрет. Проверка настроек не отправляет запросов.',add('add-tool','Добавить инструмент')+button('add-knowledge-tool','Подключить CSV','plus','','small'));
}
function knowledgeView() {
  return panel('Документы кампании',S.docs.map((doc,i)=>{
    const p='docs.'+i;
    return `<article class="entry"><div class="row"><h3>Документ ${i+1}</h3>${remove('remove',p)}</div>
      ${grid(field(p+'.id','Название источника')+
        field(p+'.format','Формат','select',[['md','Markdown'],['txt','Текст'],['csv','CSV'],['json','JSON']]))}
      ${field(p+'.content','Содержимое','area')}${field(p+'.commercial','Коммерческий источник','check')}</article>`;
  }).join('')||empty('Добавьте первый источник','Загрузите файл или внесите текст вручную.'),
  `Версия ${S.c.knowledge_version}. При сохранении список документов обновится целиком. Затем опубликуйте кампанию.`,
  `<div class="actions">${add('add-doc','Добавить')}<label class="filebutton">Загрузить файл<input type="file" id="file-doc" accept=".txt,.md,.csv,.json"></label></div>`)+
    (S.c.template==='agro'?panel('Прайс для голосовой проверки',
      '<p>Загрузите CSV в кодировке UTF-8. Укажите такое же название, как в поле источника цен на вкладке «Сценарий», и отметьте «Коммерческий источник».</p>'+
      '<details><summary>Как подготовить CSV</summary><p>Разделитель — запятая. Названия столбцов и порядок должны совпадать.</p>'+
      '<code class="csv-header">resource,period,price,unit,vat,basis,valid_from,valid_until</code>'+
      '<p>Укажите культуру в именительном падеже, текущий месяц в формате ГГГГ-ММ и цену в целых рублях от 1 до 999999. Единица — ₽/т. Для НДС укажите «с НДС» или «без НДС», для отгрузки — «самовывоз» или «доставка».</p>'+
      '<p>Начало и конец действия укажите в формате ГГГГ-ММ-ДДTчч:мм:сс со смещением часового пояса. Сохраните базу и повторно опубликуйте кампанию.</p></details>'):'')+
    panel('Проверить поиск',`<form id="search-doc" class="inline">${input('Поисковый запрос','query','','search','required')}
      ${select('Источник цен','source',[['','Общий поиск'],...S.docs.filter(x=>x.commercial).map(x=>x.id)])}<button>Найти</button></form>
      <div id="matches"></div>`,'Поиск выполняется по сохранённой базе.');
}
const publishedFields=()=>S.c.published_fields?.length?S.c.published_fields:S.c.blocks.schema.fields;
function simulateView(){
  if(!S.c.published_version)return empty('Сначала опубликуйте кампанию','Чтобы проверить голос, диалог и правила карточки, нажмите «Опубликовать» и подтвердите настройки. Звонков не будет.');
  return (trainingEnabled()?panel('Тренировка с записью','<p>Проверьте синтетический разговор и подтвердите источники чисел в отдельном учебном сеансе.</p>','',button('training-list','Открыть тренировки','wave')):'')+dialoguePanel()+panel('Проверка карточки',`<form id="sample-form">${grid(publishedFields().map((f,i)=>{
    const val=S.example?.[f.key];
    if(f.type==='array<object>')return `<div class="wide entry"><div class="row"><h3>${esc(f.label||f.key)}</h3>
      ${button('sample-add','Добавить позицию','plus',i,'small')}</div>${list(val).map((row,j)=>`<div class="entry">
      <div class="row"><strong>Позиция ${j+1}</strong>${remove('sample-delete',i+':'+j)}</div>
      ${grid(f.fields.map((c,k)=>sampleField(c,row[c.key],i+'-'+j+'-'+k)).join(''))}</div>`).join('')}</div>`;
    return sampleField(f,val,String(i));
  }).join(''))}${input('Неудачных уточнений','failures',0,'number','min="0" step="1" required')}<div class="actions"><button class="primary">Проверить правила</button></div></form><div id="simulation"></div>`,
  'Проверяются опубликованные правила. Пустое значение означает, что ответ неизвестен. Звонок не создаётся.');
}
function sampleField(f,val,name){
  const title=f.label||f.key;
  return ['boolean','enum'].includes(f.type)?select(title,name,[['','Не указано'],...(f.type==='enum'?f.options:[['true','Да'],['false','Нет']])],val):
    input(title,name,val??'',f.type==='number'?'number':'text',f.type==='datetime'?'placeholder="Дата и время с зоной"':'step="any"');
}
function readSample() {
  const form=new FormData($('#sample-form'));
  const value=(f,key)=>{const v=form.get(key);return v===''?null:f.type==='boolean'?v==='true':f.type==='number'?Number(v):v;};
  S.example=Object.fromEntries(publishedFields().map((f,i)=>[f.key,f.type!=='array<object>'?value(f,String(i)):
    list(S.example?.[f.key]).map((row,j)=>Object.fromEntries([['item_id',row.item_id],
      ...f.fields.map((c,k)=>[c.key,value(c,i+'-'+j+'-'+k)])]))]));
  return S.example;
}


const schedule=[['pause_minutes','Общая пауза, мин'],['recheck_minutes','Повторная проверка, мин'],
  ['cross_campaign_minutes','Пауза между кампаниями, мин'],['lateness_minutes','Допуск опоздания, мин'],
  ['protection_minutes','Защита мощности, мин'],['stale_seconds','Проверка активности, с'],['asr_final_seconds','Ожидание конца реплики, с']];
function deliveryView() {
  const p='c.blocks.delivery.', d=S.c.blocks.delivery;
  return panel('Подключение и расписание',grid(
    field(p+'line_id','Линия ОАТС','select',[['','Выберите линию'],...S.tree.lines])+
    field(p+'did','Исходящий номер','select',[['','Выберите номер'],...S.p.dids.filter(x=>S.tree.dids.includes(x))])+
    field(p+'timezone','Часовой пояс кампании')+field(p+'window_start','Начало рабочего окна','time')+
    field(p+'window_end','Конец рабочего окна','time')+field(p+'evening_start','Начало вечера','time'),'three')+
    '<h3>Дни недели</h3><div class="checks">'+['Пн','Вт','Ср','Чт','Пт','Сб','Вс'].map((day,i)=>
      `<label class="check"><input type="checkbox" data-array="${p}days" value="${i+1}" ${d.days.includes(i+1)?'checked':''}> ${day}</label>`).join('')+'</div>',
    'Часовой пояс контакта имеет приоритет над часовым поясом кампании.')+
    panel('Ограничения кампании',grid([['attempt_limit','Попыток на номер'],['busy_minutes','При занятости, мин'],
      ['no_answer_minutes','Если нет ответа, мин'],['weight','Вес в очереди'],['limit','Параллельных звонков']].map(([k,l])=>
        field(p+k,l,'number',[],'min="1" step="1"')).join(''),'three'));
}
function cancellation(j){
  if(j.state==='waiting'&&['initial','retry'].includes(j.basis))return 'cancel_waiting';
  if(['waiting','held','reserved','admitted'].includes(j.state)&&['schedule_date','callback_evening'].includes(j.basis))return 'cancel_slot';
  return null;
}
function promisePanel(q) {
  const promises=list(q.promises);
  if(!promises.length)return '';
  return panel('Обещанные звонки',table(['Получатель','Время звонка','Крайний срок','Защита мощности','Риск'],
    promises.map(v=>{
      const job=q.jobs.find(j=>j.job_id===v.job_id);
      const c=q.contacts.find(c=>c.contact_id===job?.contact_id);
      return [esc(c?.enterprise||c?.phone||job?.contact_id||'—'),esc(date(v.due_at)),esc(date(v.deadline)),
        v.protected?pill('Защищена','green'):'Не зарезервирована',v.at_risk?pill('Под риском','red'):'Не выявлен'];
    })),`По состоянию на ${date(q.now)}.`);
}
function queueView(){
  const q=S.queue, jobs=list(q.jobs), contacts=list(q.contacts), selected=q.run_id;
  const strip=tabs([['queue','Очередь'],['contacts','Контакты'],['delivery','Телефония'],['limits','Лимиты и время']],S.tab,'tab');
  if(S.tab==='delivery')return strip+deliveryView();
  if(S.tab==='limits'){
    return strip+panel('Загрузка ресурсов',q.resources.length?table(['Ресурс','Занято','Защищено','Предел','Версия',''],q.resources.map((r,i)=>
      [esc(word(r.kind||r.resource_key)),esc(r.used),esc(r.protected??'—'),esc(r.limit??'Не задан'),esc(r.version),button('limit','Изменить','',i,'small')])):empty('Ресурсы не назначены'))+
      panel('Общие интервалы',`<form id="timing">${grid(schedule.map(([k,l])=>input(l,k,q.time.values[k],'number',
        `required min="${['pause_minutes','cross_campaign_minutes'].includes(k)?0:1}" step="1"`)).join(''),'three')}
        <p id="heartbeat" class="hint" ${q.time.values.stale_seconds>10?'hidden':''}>Проверка не реже, чем раз в 10 секунд, может вызвать лишние сверки активности.</p>
        <button class="primary">Сохранить интервалы</button></form>`,
        'Действуют для всех кампаний этого владельца. Изменения не создают звонков.');
  }
  if(S.tab==='contacts')return strip+panel('Контакты кампании',
    contacts.length?`<div class="row"><label class="check"><input type="checkbox" id="check-all" ${contacts.some(c=>!c.blocked)&&contacts.every(c=>c.blocked||S.checked.has(c.contact_id))?'checked':''}> Все доступные</label>
      ${button('start','Начать запуск','phone','','primary')}</div>`+
      table(['','Предприятие','Телефон','Часовой пояс','Ограничение'],contacts.map(c=>[
        `<input type="checkbox" aria-label="Выбрать ${esc(c.phone)}" data-contact="${esc(c.contact_id)}"
          ${S.checked.has(c.contact_id)?'checked':''} ${c.blocked?'disabled':''}>`,esc(c.enterprise||'—')+(c.fields&&Object.keys(c.fields).length?details(c.fields):''),`<span class="phone-number">${esc(c.phone)}</span>`,
        esc(c.timezone||'По кампании'),c.active_run_id?button('active-run','Уже в работе','',c.active_run_id,'flat small'):c.blocked?stage('blocked'):'—'])):
      empty('Контактов пока нет','Загрузите CSV или вставьте таблицу из буфера обмена.','', 'team'),
    `Записей в базе: ${contacts.length}. Перед запуском выберите получателей.`,button('import','Импорт контактов','plus','','small'));
  const metrics=[['Контакты',contacts.length],['Задания',jobs.length],['Обещания под риском',q.at_risk??'Нет оценки']];
  return strip+`<div class="stats">${metrics.map(([k,v])=>`<div><span>${k}</span><strong>${esc(v)}</strong></div>`).join('')}</div>`+
    panel('Запуски',`${selected?`<div class="inline">${select('Запуск','run',q.runs.map(r=>[r.run_id,r.run_id+' · '+word(r.state)]),selected,'id="run-picker"')}
      ${stage(q.state)}${button('pause','Приостановить')}${button('resume','Возобновить')}</div>
      <p class="hint">Паузы: ${list(q.pauses).map(v=>esc(word(v))).join(', ')||'нет'}</p>`:
      empty('Нет запусков','Подготовьте выборку контактов и укажите срок.',button('tab','Открыть контакты','team','contacts','primary'),'phone')}`,
      'Внешний набор выключен. Время указано для зоны '+zone()+'.',button('import','Импорт контактов','plus','','small'))+
    promisePanel(q)+panel('Очередь и отложенные звонки',jobs.length?table(['Получатель','Задание и линия','Проверить задание','Набор не ранее','Причина','Управление'],jobs.map((j,i)=>{
      const c=contacts.find(v=>v.contact_id===j.contact_id);
      const cancel=cancellation(j);
      const times=`<small>Проверено · ${esc(date(j.checked_at))}</small>`;
      const reason=word(j.reason||j.basis||'—');
      return [`${esc(c?.enterprise||c?.phone||j.contact_id)}<small>Срок · ${esc(date(j.due_at))}</small>`,
        stage(j.state)+`<small>${esc(word(j.line_status||'Нет попытки'))}</small>${j.next_action==='manager_review'?pill('Передано на разбор','red'):''}`,
        esc(date(j.next_check_at))+times,
        j.dial_not_before?esc(date(j.dial_not_before)):j.state==='waiting'?'Срок неизвестен · нужна сверка':'—',
        `${esc(reason)}${j.limiter&&j.limiter!==j.reason?`<small>${esc(word(j.limiter))}</small>`:''}`,
        `<div class="job-actions">${button('job','Разобрать','',i,'small')}${cancel?button('cancel-slot',cancel==='cancel_slot'?'Отменить слот':'Отменить','',i,'danger small flat'):''}</div>`];
    }),'jobs'):empty('В очереди нет заданий'));
}
function importBox(){
  const old=S.importDraft||{};
  const extras=(S.c.published_version?S.c.published_fields:S.c.blocks.schema.fields)
    .filter(f=>!['phone','enterprise','timezone'].includes(f.key)&&f.type!=='array<object>');
  dialog('Импорт контактов',`<p>CSV разделяется запятыми, вставленная таблица — табуляцией. Первая строка содержит заголовки.</p>
    ${grid(select('Источник','source',[['csv','CSV'],['paste','Вставка таблицы']],old.source)+
      box('Файл в UTF-8','<input type="file" id="contact-file" accept=".csv,.tsv,.txt">'))}
    ${box('Таблица','<textarea name="text" rows="6" required>'+esc(old.text)+'</textarea>')}
    <h3>Названия колонок в таблице</h3>${grid(input('Телефон','phone',old.phone??'phone','text','required')+
      input('Предприятие','enterprise',old.enterprise)+input('Часовой пояс','timezone',old.timezone)+
      extras.map((f,i)=>input((f.label||f.key)+(f.required_before_call?' · обязательно':''),'x'+i,old['x'+i]||'')).join(''),'three')}`,
    'Проверить строки',async data=>{
      const values=S.importDraft=Object.fromEntries(data);
      const mapping=Object.fromEntries(['phone','enterprise','timezone'].filter(k=>values[k].trim()).map(k=>[k,values[k].trim()]));
      for(const [i,f] of extras.entries()){
        const col=values['x'+i]?.trim();
        if(col)Object.defineProperty(mapping,f.key,{value:col,enumerable:true});
      }
      const preview=await api(campaign('/import/preview'),'POST',{source:values.source,text:values.text,mapping});
      dialog('Проверка контактов',`<p>Принято: ${esc(preview.accepted)} · Дубли: ${esc(preview.duplicates)} · Ошибки: ${esc(preview.errors)}</p>`+
        table(['Строка','Телефон','Предприятие','Статус','Замечания'],preview.rows.map(r=>[esc(r.row_number),`<span class="phone-number">${esc(r.phone)}</span>`,
        esc(r.enterprise)+(r.fields?details(r.fields):''),stage(r.status),Object.keys(r.errors).length?details(r.errors):'—']))+button('import','Исправить таблицу'),
        preview.accepted?'Подтвердить импорт':'',async()=>{
          const receipt=await api(campaign('/import'),'POST',{import_id:preview.import_id});
          S.importDraft=null;S.tab='contacts';S.checked=new Set(list(receipt.contact_ids));
          await loadQueue();render();flash('Импорт подтверждён');
        });
      return false;
    });
}
async function loadQueue(){
  S.queue=await api(campaign('/queue')+(S.run?'?run_id='+enc(S.run):''));
  S.run=S.queue.run_id||'';
  S.checked=new Set(S.queue.contacts.filter(c=>!c.blocked&&S.checked.has(c.contact_id)).map(c=>c.contact_id));
}
async function command(kind,opts) {
  const q=S.queue;
  const body={kind,command_id:uuid(),...(kind==='start'?{version:0}:{version:q.version,run_id:q.run_id}),...opts};
  const receipt=await api(campaign('/commands'),'POST',body);
  if(receipt.run_id)S.run=receipt.run_id;
  await loadQueue();
  const tree=await api('/tree');
  for(const item of S.tree.managers){
    const live=tree.managers.find(m=>m.id===item.id);
    if(live)item.usage=live.usage;
  }
  S.tab='queue';render();
  if(!['ok','applied','accepted','created','started','updated'].includes(receipt.outcome)){
    dialog('Ответ диспетчера',details(receipt));return false;
  }
  flash('Команда принята · '+word(receipt.outcome));
}
function pauseDialog(kind){
  const q=S.queue, managerID=q.manager_id;
  const display=id=>{
    const manager=S.tree.managers.find(m=>m.id===id);
    return manager?'«'+manager.name+'» · '+manager.id:(id||'не определён');
  };
  const allowed=!!managerID&&q.manager_pause_allowed===true&&managerID===q.current_manager_id&&managerID===S.manager.id;
  const scope=box('Область команды',`<select name="level">
    <option value="run">Только текущий запуск</option>
    <option value="campaign">Вся кампания</option>
    <option value="manager" ${allowed?'':'disabled'}>Все кампании менеджера</option></select>`);
  const explanation=allowed?'<p>Для уровня «Все кампании менеджера» команда затронет все кампании этого профиля.</p>':
    `<p id="manager-pause-locked" class="hint">Сейчас кампания назначена менеджеру ${esc(display(q.current_manager_id))}.
    Управление всеми кампаниями менеджера недоступно. Откройте актуальный запуск у действующего менеджера.</p>`;
  dialog(kind==='pause'?'Приостановить работу':'Возобновить работу',
    scope+`<p>Кампания «${esc(S.c.name)}» · запуск ${esc(q.run_id)}.</p>
    <p>Менеджер этого запуска ${esc(display(managerID))}.</p>`+explanation+
    '<p>Остальные ограничения продолжат действовать.</p>','Подтвердить',data=>{
      const level=data.get('level');
      if(!['run','campaign','manager'].includes(level)||q!==S.queue||level==='manager'&&!allowed)
        throw Error('Область команды изменилась. Откройте очередь заново.');
      return command(kind,{level,...(level==='manager'?{manager_id:managerID}:{})});
    });
}
function startDialog(){
  const selected=S.queue.contacts.filter(c=>!c.blocked&&S.checked.has(c.contact_id));
  if(!selected.length)throw Error('Выберите хотя бы один доступный контакт.');
  if(!S.c.published_version)throw Error('Сначала опубликуйте кампанию.');
  dialog('Создать запуск',`<p>Кампания «${esc(S.c.name)}». Получателей: ${selected.length}. Внешний набор выключен.</p>
    ${grid(input('Начать','start','','datetime-local')+input('Завершить','end','','datetime-local'))}
    <p class="hint">Время браузера · ${esc(Intl.DateTimeFormat().resolvedOptions().timeZone)}. Если начало не задано, запуск начнётся сразу.</p>`,
    'Подтвердить запуск',data=>{
      const body={contact_ids:selected.map(r=>r.contact_id)};
      if(data.get('start'))body.starts_at=new Date(data.get('start')).toISOString();
      if(data.get('end'))body.ends_at=new Date(data.get('end')).toISOString();
      return command('start',body);
    });
}
const plainFilters=(filters=S.filters)=>Object.fromEntries(Object.entries(filters).filter(([,v])=>v!==''&&v!=null));
async function getResults(filters=S.filters) {
  const filter=new URLSearchParams(plainFilters(filters));
  const published=!!S.c.published_version;
  if(published)filter.set('snapshot','true');
  try{
    const [results,refusals]=await Promise.all([api(campaign('/results?'+filter)),api(campaign('/refusals'))]);
    if(!Array.isArray(results.rows)||!Array.isArray(refusals.rows)||
       (published&&(typeof results.snapshot_version!=='string'||!/^[a-f0-9]{64}$/.test(results.snapshot_version))))
      throw Error('Сервер не подтвердил версию выборки.');
    Object.assign(S,{filters,rows:results.rows,total:results.total,refusals:refusals.rows,resultError:null,
      resultSnapshot:published?{cid:S.c.id,version:results.snapshot_version}:null});
  }catch(error){
    Object.assign(S,{filters:{},rows:[],refusals:[],total:0,resultSnapshot:null,resultError:error.message||'Нет ответа от сервера.'});
  }
}
function filterChanged(){
  const form=$('#filters');
  if(!form)return false;
  const draft=plainFilters(Object.fromEntries(new FormData(form))), applied=plainFilters();
  return [...Object.keys(draft),...Object.keys(applied)].some(k=>draft[k]!==applied[k]);
}
const axes=['technical_status','stage','next_action','refusal_status'];
const axisNames={technical_status:['line'],business_outcome:['outcome','business','stage'],next_action:['action'],stage:['funnel_stage'],refusal_status:['activity']};
const val=(r,k)=>{
  const candidates=Object.hasOwn(axisNames,k)?[k,...axisNames[k]]:[k];
  const direct=candidates.flatMap(key=>[r[key],r.axes?.[key]]).find(v=>v!==undefined);
  const v=direct!==undefined?direct:r.fields?.[k]??r.tables?.[k]??r.card?.[k];
  return v&&typeof v==='object'&&Object.hasOwn(v,'value')?v.value:v;
};
function fact(cell,aid) {
  if(cell==null||typeof cell!=='object'||!Object.hasOwn(cell,'value'))return details(cell);
  const links=[cell.source].flat().filter(Boolean).map(s=>{
    const ref=typeof s==='string'?{attempt_id:aid,source_id:s}:s;
    return ref.source_id?button('fact-source','Источник','',JSON.stringify([ref.attempt_id||aid,ref.source_id]),'small flat'):'';
  });
  return `<span class="fact">${details(cell.value)} ${esc(cell.unit||'')}</span>`+
    (cell.status?`<span class="muted">${esc(word(cell.status))}</span>`:'')+links.join('');
}
const who=r=>val(r,'enterprise')||r.phone_e164||r.phone||r.contact_id||r.attempt_id||'Без названия';
function resultsView(){
  if(S.resultError)return '<div id="results-error" role="alert">'+empty('Не удалось загрузить результаты',
    S.resultError+' Фильтры сброшены. Выгрузка недоступна до обновления данных.',
    button('retry-results','Загрузить заново','refresh'))+'</div>';
  const fields=publishedFields();
  const head=tabs([['board','Воронка'],['list','Таблица и позиции'],['refusals','База отказов']],S.mode,'mode');
  if(S.mode==='refusals')return head+panel('База отказов',S.refusals.length?table(['Контакт','Причина','Область','Время',''],
    S.refusals.map((r,i)=>[esc(who(r)),esc(word(r.reason||r.kind)),esc(word(r.scope)),esc(date(r.occurred_at||r.created_at)),button('refusal','Разобрать','',i,'small')])):empty('В кампании нет отказов'));
  const f=S.filters;
  const filters=panel('Фильтры',`<form id="filters">${grid(input('Поиск','q',f.q,'search')+
    select('Менеджер при звонке','manager_id',[['','Все менеджеры'],...S.tree.managers.map(m=>[m.id,m.name])],f.manager_id)+
    select('Этап','stage',[['','Все этапы'],...S.c.blocks.funnel.stages],f.stage)+
    input('ID запуска','run_id',f.run_id)+input('Статус связи','technical_status',f.technical_status,'search','list="line-states"')+
    select('Статус отказа','refusal_status',[['','Любой'],['active','Активен'],['refused_non_target','Не подходит'],['refused_do_not_call','Больше не звонить']],f.refusal_status)+
    input('Итог','business_outcome',f.business_outcome)+input('Следующее действие','next_action',f.next_action,'search','list="next-actions"')+
    select('Срочность','urgent',[['','Любая'],['true','Срочно'],['false','Обычная']],f.urgent)+
    select('Полнота','incomplete',[['','Любая'],['true','Неполные'],['false','Полные']],f.incomplete),'three')}
    <datalist id="line-states">${options(['answered','no_answer','busy','failed','rejected','cancelled'].map(k=>[k,word(k)]))}</datalist>
    <datalist id="next-actions">${options(actions)}</datalist>
    <div class="actions"><button class="primary">Применить</button>${button('reset-filters','Сбросить')}</div></form>`,
    'Выбрана кампания «'+S.c.name+'» менеджера «'+S.manager.name+'». Выгрузка учитывает все применённые фильтры.');
  const resultBar=`<div class="row toolbar"><div><strong>Результатов: ${esc(S.rows.length)}</strong>
    <p class="hint" id="snapshot-note">Оба формата сохранят показанную выборку. Для новых результатов нажмите «Обновить».</p>
    <p id="unapplied-filters" hidden>Примените изменённые фильтры перед выгрузкой.</p></div><div class="actions">
    ${button('export','CSV · ZIP','download','csv','small')}${button('export','JSON','download','json','small')}</div></div>`;
  if(!S.rows.length)return head+filters+(S.c.published_version?resultBar:'')+empty(Object.keys(plainFilters()).length?'По этим условиям ничего нет':'В кампании пока нет результатов',
    'Результаты появятся после обработки звонков.',Object.keys(plainFilters()).length?button('reset-filters','Сбросить фильтры'):'','board');
  if(S.mode==='list'){
    const common=Array.from(new Set(S.rows.flatMap(r=>Object.keys(r.fields||{})))).filter(key=>key!=='enterprise')
      .map(key=>fields.find(f=>f.key===key)||{key});
    const base=table(['Контакт','Запуск',...axes.map(k=>names[k]),...common.map(f=>f.label||f.key),''],S.rows.map((r,i)=>[esc(who(r)),esc(r.run_id),
      ...axes.map(k=>stage(val(r,k))),...common.map(f=>fact(r.fields?.[f.key],r.attempt_id)),button('result','Открыть','',i,'small')]),'summary-grid');
    const child=historicalTables(fields,S.rows).map(f=>{
      const rows=S.rows.flatMap((r,i)=>list(r.tables?.[f.key]??val(r,f.key)??(f.key==='items'?r.items:undefined)).map(row=>[esc(who(r)),esc(row.item_id),...f.fields.map(c=>fact(row.fields?.[c.key]??row[c.key],r.attempt_id)),
        button('result','Источник','',i,'small')]));
      return panel(f.label||f.key,rows.length?table(['Контакт','ID позиции',...f.fields.map(c=>(c.label||c.key)+(c.unit?' · '+c.unit:'')),''],rows):empty('Нет позиций'));
    });
    return head+filters+resultBar+panel('Карточки',base)+child.join('');
  }
  const stages=Array.from(new Set([...S.c.blocks.funnel.stages,...S.rows.map(r=>val(r,'stage')||'Без этапа')]));
  return head+filters+resultBar+`<div class="kanban">${stages.map(k=>{
    const col=S.rows.filter(r=>(val(r,'stage')||'Без этапа')===k);
    return `<section><div class="row"><h3>${esc(k)}</h3>${pill(col.length)}</div>${col.map(r=>
      `<button class="ticket" type="button" data-act="result" data-id="${S.rows.indexOf(r)}"><strong>${esc(who(r))}</strong>
       <span>${esc(word(val(r,'business_outcome')||'—'))}</span><span>${esc(word(val(r,'next_action')||'—'))}</span>
       <div class="meta">${stage(val(r,'technical_status'))}${val(r,'refusal_status')&&val(r,'refusal_status')!=='active'?stage(val(r,'refusal_status')):''}${r.urgent?pill('Срочно','red'):''}${r.incomplete?pill('Неполно'):''}</div></button>`).join('')}</section>`;
  }).join('')}</div>`;
}
function resultDetails(r,title){
  const facts=Object.entries(r.fields||{}).map(([key,v])=>[esc(publishedFields().find(f=>f.key===key)?.label||key),fact(v,r.attempt_id)]);
  const primary=facts.length?table(['Поле','Значение и источник'],facts):'';
  dialog(title,primary+details(r)+(r.source_id&&r.attempt_id?button('fact-source','Проверить цитату','wave',JSON.stringify([r.attempt_id,r.source_id])):'')+(r.attempt_id?button('attempt','Открыть журнал','time',r.attempt_id,'primary'):
    r.contact_id?button('contact-history','Найти звонки','time',r.contact_id):''));
}
function duration(ms){
  return ms==null?'—':Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0');
}
const recordingNames={ready:'Запись готова',pending:'Запись готовится',unavailable:'Материал недоступен',no_answer:'Не было ответа'};
function evidenceTimeline(a){
  const origin=Date.parse(a.started_at);
  const items=[];
  for(const [stamp,title] of [['started_at','Начало попытки'],['ringing_at','Гудки'],['answered_at','Ответ'],['ended_at','Завершение']])
    if(a[stamp])items.push({at:Date.parse(a[stamp]),label:title});
  for(const [listKey,title] of [['admissions','Допуск'],['line_events','Линия'],['events','Событие'],['tools','Операция']]){
    for(const entry of list(a[listKey])){
      const at=entry.occurred_at?Date.parse(entry.occurred_at):Number.isFinite(entry.at_ms)?origin+entry.at_ms:NaN;
      const label=word(entry.kind||entry.decision||entry.tool_id||entry.status||entry.event_id);
      items.push({at,label:title+(label?' · '+label:''),entry});
    }
  }
  if(!items.length)return '<p class="hint">События пока не поступили.</p>';
  const content=items.sort((a,b)=>(Number.isFinite(a.at)?a.at:Infinity)-(Number.isFinite(b.at)?b.at:Infinity)).map(row=>{
    const stamp=Number.isFinite(row.at)?date(new Date(row.at)):'Нет времени';
    const label=`<time>${esc(stamp)}</time><span>${esc(row.label)}</span>`;
    return `<li>${row.entry?`<details><summary>${label}</summary>${details(row.entry)}</details>`:label}</li>`;
  });
  return `<ol class="timeline">${content.join('')}</ol>`;
}
function attemptInfo(name,value){
  let absent='';
  if(name==='Итог')absent='Итог ещё не поступил.';
  if(name==='Отказ')absent='Отказ не зарегистрирован.';
  return `<details><summary>${name}</summary>${value==null&&absent?`<p>${absent}</p>`:details(value)}</details>`;
}
function historicalTables(fields,rows){
  const map=new Map(fields.filter(f=>f.type==='array<object>').map(f=>[f.key,{...f,fields:[...f.fields]}]));
  for(const r of rows){
    for(const [key,items] of Object.entries(r.tables||{})){
      if(!map.has(key))map.set(key,{key,fields:[]});
      const record=map.get(key);
      const known=new Set(record.fields.map(f=>f.key));
      for(const row of list(items))for(const name of Object.keys(row.fields||{})){
        if(!known.has(name)){record.fields.push({key:name});known.add(name);}
      }
    }
  }
  return [...map.values()];
}
function trackView(a,n){
  const audio=a.recording_state==='ready'&&list(a.tracks).length?a.tracks.map((t,i)=>
    `<label class="audio">${icon('wave')}${t.direction==='in'?'Собеседник':'Менеджер'}
    <audio controls preload="none" id="audio-${n}-${i}" src="/api${campaign('/attempts/'+enc(a.attempt_id)+'/audio/'+enc(t.track_id))}"></audio></label>`).join(''):
    `<p>${esc(recordingNames[a.recording_state]||'Материал недоступен')}</p>`;
  const script=list(a.utterances).map((u,index)=>{
    const track=list(a.tracks).findIndex(t=>t.track_id===u.track_id);
    const offset=u.audio_start_ms??(u.start_ms-(a.tracks[track]?.start_ms||0));
    return `<div class="utterance" tabindex="-1" id="line-${n}-${index}">${button('seek',duration(u.start_ms),'',n+':'+track+':'+offset,'flat small',
      track===-1||a.recording_state!=='ready'?'disabled':'')}<div><strong>${esc(word(u.speaker))}</strong><p>${esc(u.text)}</p></div></div>`;
  }).join('');
  const top=`<div class="meta">${stage(a.status)}${pill(a.phone_e164||'Номер недоступен')}${pill('План · '+(a.plan_version??'—'))}${pill('Запуск · '+(a.run_version??'—'))}${pill(recordingNames[a.recording_state]||'Материал недоступен')}</div>`;
  return panel('Попытка '+a.attempt_id,top+audio+`<h3>Ход попытки</h3>${evidenceTimeline(a)}<h3>Расшифровка</h3>${script||'<p class="muted">Реплики не поступили</p>'}
    <h3>Источники цифр</h3><div class="actions">${list(a.sources).map((s,i)=>button('source',(s.kind==='tool'?'Операция ':'Цитата ')+s.source_id,'',n+':'+i,'small')).join('')||'Нет источников'}</div>
    ${[['История допуска',a.admissions],['События на линии',a.line_events],['События и команды',a.events],['Вопросы',a.questions],['Запросы API',a.tools],['Итог',a.result],['Отказ',a.refusal]].map(([k,v])=>attemptInfo(k,v)).join('')}<details><summary>Сведения о попытке</summary>${details(Object.fromEntries(Object.entries(a).filter(([k])=>!['admissions','line_events','events','tools','sources','tracks','questions','utterances','result','refusal'].includes(k))))}</details>`,
      'Контакт '+a.contact_id+' · Запуск '+a.run_id,button('unselect','Убрать','close',n,'small flat'));
}
function trainingEnabled(){
  return S.tree?.studio?.training===true;
}
function trainingUrl(sid,suffix=''){
  if(!trainingEnabled())throw Error('Тренировки не разрешены на этом сервере.');
  return campaign('/training'+(sid?'/'+enc(sid):'')+suffix);
}
function checkSession(session,sid){
  if(session?.kind!=='training'||!session.session_id||(sid&&sid!==session.session_id)||
      session.campaign_id!==S.c.id||session.synthetic!==true||session.dial!==false||session.consent!==true||
      !Array.isArray(session.operations)||session.operations.length||!Array.isArray(session.utterances))
    throw Error('Сервер не подтвердил учебный сеанс этой кампании.');
  return session;
}
async function trainingPage(sid){
  if(!trainingEnabled())throw Error('Тренировки недоступны.');
  const session=sid?checkSession(await api(trainingUrl(sid)),sid):null;
  const rows=list((await api(trainingUrl())).rows);
  Object.assign(S,{page:3,tab:'training',session,trainings:rows,selected:[],contact:null,job:null});
  render();closeTree();window.scrollTo(0,0);
}
function trainingView(){
  const session=S.session;
  if(!session){
    const rows=list(S.trainings);
    const tableView=rows.length?table(['Начало','Менеджер','Публикация','Пар реплик',''],rows.map(r=>[
      esc(date(r.started_at)),esc(S.tree.managers.find(m=>m.id===r.manager_id)?.name||r.manager_id),
      esc(r.config_version),esc(r.turn_count),button('training-open','Открыть','',r.session_id,'small')])):
      empty('Учебных записей пока нет','Для тренировки нужна опубликованная кампания.','','wave');
    return panel('Тренировки',tableView,'Вход и ответ озвучивает локальный синтезатор. Записи доступны до остановки сервера. Телефония и внешние операции не используются.',
      button('training-new','Новая тренировка','plus','','primary',S.c.published_version?'':'disabled'));
  }
  const sid=session.session_id, fields=list(session.numeric_fields);
  const title=`Публикация ${session.config_version} · Профиль ${session.manager_version} · ${date(session.started_at)}`;
  const ask=session.turn_count>=16?'<p>Сеанс завершён. Для следующих реплик создайте новую тренировку.</p>':session.config_version===S.c.published_version?
    `<form id="training-turn" class="inline">${input('Синтетическая реплика','text','','text','maxlength="180" required autocomplete="off"')}
    <button class="primary" type="submit">${icon('wave')} Озвучить и получить ответ</button></form>
    <div id="training-progress" role="status"></div><p class="hint">Используйте только вымышленные сведения. Пары реплик · ${esc(session.turn_count)} из 16. Записи доступны до остановки сервера.</p>`:
    '<p>Здесь сохранена прежняя версия кампании. Откройте новую тренировку для следующего диалога.</p>';
  const conversations=session.utterances.map((u,i)=>{
    const incoming=u.direction==='in',track=list(session.tracks).find(t=>t.track_id===u.track_id);
    const audio=track?`<audio id="training-audio-${i}" controls preload="none" aria-label="Учебная реплика ${i+1}"
      src="/api${trainingUrl(sid,'/audio/'+enc(track.track_id))}"></audio>`:'<p>Аудиозапись не поступила.</p>';
    return `<article data-direction="${incoming?'in':'out'}" class="training-line">
      <div class="row"><strong>${incoming?'Распознано из учебной реплики':'Ответ менеджера'}</strong>
      ${pill(duration(u.start_ms))}</div><p class="transcript">${esc(u.text)}</p>
      <small>${esc(u.model||'')}</small><div class="row">${audio}${incoming&&fields.length?button('training-quote','Подтвердить число','check',u.utterance_id,'small'):''}</div></article>`;
  }).join('');
  const current=list(session.fields),sources=list(session.sources);
  const row=source=>{
    const f=fields.find(field=>field.field===source.field);
    const old=sources.find(p=>p.source_id===source.replaces);
    const correction=old?`<small>Ранее · ${esc(old.value)}</small>`:'';
    return [esc(source.item_id),esc(f?.label||source.field),`<strong>${esc(source.value)} ${esc(f?.unit||'')}</strong>${correction}`,
      button('training-source','«'+source.quote+'»','wave',source.source_id,'small flat')];
  };
  const top=panel('Учебный сеанс',ask,title,button('training-list','Все тренировки','time','','small'));
  const values=panel('Подтверждённые значения',current.length?
    table(['Позиция','Поле','Значение','Цитата'],current.map(row),'training-fields'):'<p>Подтвердите число в распознанной реплике, чтобы добавить значение.</p>',
    'Исправления сохраняют ссылку на предыдущую реплику.');
  const history=sources.length?panel('История значений',
    table(['Позиция','Поле','Значение','Цитата','Состояние'],sources.map(s=>[...row(s),
      current.some(v=>v.source_id===s.source_id)?pill('Действует','green'):pill('Исправлено')]),'training-history')):'';
  return `<div id="training" data-session="${esc(sid)}">${top}
    ${panel('Запись и расшифровка',conversations||'<p>Введите первую реплику, чтобы начать диалог.</p>')}
    ${values}${history}</div>`;
}
function newTraining(){
  if(!S.c.published_version)throw Error('Сначала опубликуйте кампанию.');
  dialog('Новая тренировка',`<p>«${esc(S.c.name)}» · версия ${esc(S.c.published_version)}</p>
    <p>Менеджер и собеседник будут говорить синтетическими голосами. Текст, аудио и подтверждённые значения останутся в памяти до остановки сервера. Сеанс не попадёт в список звонков.</p>
    <label class="check"><input type="checkbox" required name="consent"> Согласен сохранить учебные записи без персональных данных</label>`,
    'Создать сеанс',async data=>{
      if(!data.has('consent'))throw Error('Подтвердите сохранение записей.');
      const session=checkSession(await api(trainingUrl(),'POST',{config_version:S.c.published_version,consent:true}));
      S.session=session;render();modal.close();$('#training-turn input')?.focus();
    });
}
async function trainingTurn(text){
  if(!trainingEnabled())throw Error('Тренировки недоступны.');
  if(!text.trim())throw Error('Введите реплику для тренировки.');
  const sid=S.session.session_id;
  const controls=$('#training-turn').elements;
  for(const el of controls)el.disabled=true;
  const status=$('#training-progress');
  status.textContent='Синтез, распознавание и подготовка ответа…';
  try{
    const reply=await api(trainingUrl(sid,'/turn'),'POST',{text:text.trim(),request_id:uuid()},false,AbortSignal.timeout(105000));
    S.session=checkSession(reply,sid);render();
    const lines=root.querySelectorAll('.training-line');
    lines[Math.max(0,lines.length-2)]?.scrollIntoView({block:'center'});
  }finally{status.textContent='';for(const el of controls)el.disabled=false;}
}
function numericRanges(text){
  const words=/\d+(?:[.,]\d+)?|(?:двадцать|тридцать|сорок|пятьдесят|шестьдесят|семьдесят|восемьдесят|девяносто)(?:\s+(?:один|одна|одно|два|две|три|четыре|пять|шесть|семь|восемь|девять))?|(?:одиннадцать|двенадцать|тринадцать|четырнадцать|пятнадцать|шестнадцать|семнадцать|восемнадцать|девятнадцать|десять|ноль|нуль|один|одна|одно|два|две|три|четыре|пять|шесть|семь|восемь|девять)/giu;
  return Array.from(text.matchAll(words)).filter(m=>!/\p{L}/u.test(text[m.index-1]||'')&&!/\p{L}/u.test(text[m.index+m[0].length]||''));
}
function sourceEditor(uid){
  const session=S.session;
  const line=session.utterances.find(u=>u.utterance_id===uid&&u.direction==='in');
  if(!line)throw Error('Нет входящей реплики для подтверждения.');
  const current=list(session.fields),names=Array.from(new Set(current.map(c=>c.item_id)));
  const options=list(session.numeric_fields).map(f=>[f.field,(f.label||f.field)+(f.unit?' · '+f.unit:'')]);
  const ranges=numericRanges(line.text);
  const presets=ranges.map(m=>button('training-range',m[0],'',m.index+':'+(m.index+m[0].length),'small')).join('');
  let span=null;
  dialog('Подтвердить число',`<p>Выберите число или выделите его в расшифровке без единицы измерения.</p>
    ${box('Реплика','<textarea id="training-text" readonly rows="3">'+esc(line.text)+'</textarea>')}
    <div class="actions">${presets}</div><p id="quote-value" aria-live="polite">Фрагмент не выбран</p>
    ${grid(select('Числовое поле','field',options,'','required')+input('Ключ позиции','item_id','','text','required list="training-items" autocomplete="off"'))}
    <datalist id="training-items">${names.map(v=>`<option value="${esc(v)}"></option>`).join('')}</datalist>
    <div id="training-replace"></div>`,
    'Сохранить значение',async data=>{
      if(!span)throw Error('Отметьте число в расшифровке.');
      const field=data.get('field'),item_id=data.get('item_id').trim();
      if(!item_id)throw Error('Укажите ключ позиции.');
      const old=current.find(s=>s.item_id===item_id&&s.field===field);
      if(old&&!data.has('replace'))throw Error('Подтвердите замену прежнего значения.');
      const payload={utterance_id:uid,field,item_id,...span,...(old?{replaces:old.source_id}:{})};
      const response=await api(trainingUrl(session.session_id,'/sources'),'POST',payload);
      S.session=checkSession(response,session.session_id);render();modal.close();
      $('.training-fields')?.scrollIntoView({block:'center'});
    });
  const form=$('#modal-form'),inputText=$('#training-text');
  function choose(start,end){
    const part=inputText.value.slice(start,end);
    span=part.trim()?{start_char:Array.from(line.text.slice(0,start)).length,end_char:Array.from(line.text.slice(0,end)).length}:null;
    $('#quote-value').textContent=span?'Выбрано · '+part:'Фрагмент не выбран';
  }
  inputText.onselect=()=>choose(inputText.selectionStart,inputText.selectionEnd);
  form.querySelectorAll('[data-act=training-range]').forEach(btn=>{
    btn.onclick=()=>{
      const [start,end]=btn.dataset.id.split(':').map(Number);
      inputText.focus();inputText.setSelectionRange(start,end);choose(start,end);
    };
  });
  const replace=()=>{
    const old=current.find(s=>s.field===form.elements.field.value&&s.item_id===form.elements.item_id.value.trim());
    $('#training-replace').innerHTML=old?`<label class="check"><input name="replace" type="checkbox" required>
      Исправить прежнее значение «${esc(old.value)}» с сохранением источника</label>`:'';
  };
  form.elements.field.onchange=replace;form.elements.item_id.oninput=replace;
}
async function inspectTrainingSource(id){
  const sid=S.session.session_id;
  const s=await api(trainingUrl(sid,'/sources/'+enc(id)));
  const u=s.utterance,i=S.session.utterances.findIndex(t=>t.utterance_id===s.utterance_id);
  if(s.source_id!==id||s.session_id!==sid||i<0||!u||u.utterance_id!==s.utterance_id||
     S.session.utterances[i].text!==u.text||u.track_id!==s.track_id||
     Array.from(u.text).slice(s.start_char,s.end_char).join('')!==s.quote)
    throw Error('Источник не соответствует текущей записи.');
  const text=Array.from(u.text);
  const citation=esc(text.slice(0,s.start_char).join(''))+'<mark>'+esc(s.quote)+'</mark>'+esc(text.slice(s.end_char).join(''));
  dialog('Источник значения',`<p>Позиция «${esc(s.item_id)}» · ${esc(S.session.numeric_fields.find(f=>f.field===s.field)?.label||s.field)} · ${esc(s.value)}</p>
    <blockquote>${citation}</blockquote><div class="actions">${button('training-play','Прослушать реплику','wave',i,'primary')}
    ${s.replaces?button('training-source','Предыдущее значение','time',s.replaces):''}</div>
    <details><summary>Адрес источника</summary>${details({session_id:sid,source_id:id,turn_id:s.turn_id,utterance_id:s.utterance_id,track_id:s.track_id})}</details>`);
}
async function trainingAction(act,id){
  if(!trainingEnabled())throw Error('Тренировки недоступны.');
  switch(act){
    case 'training-list':return trainingPage();
    case 'training-open':return trainingPage(id);
    case 'training-new':return newTraining();
    case 'training-quote':return sourceEditor(id);
    case 'training-source':return inspectTrainingSource(id);
    case 'training-play':{
      const audio=$('#training-audio-'+Number(id));
      if(!audio)throw Error('Аудиозапись недоступна.');
      modal.close();audio.scrollIntoView({block:'center'});
      audio.currentTime=Math.max(0,(S.session.utterances[id].audio_start_ms||0)/1000);
      try{await audio.play();}catch{throw Error('Не удалось воспроизвести запись.');}return;
    }
  }
}
function journal(){
  const modes=trainingEnabled()?tabs([['journal','Звонки'],['training','Тренировки']],S.tab,'journal-mode'):'';
  if(trainingEnabled()&&S.tab==='training')return modes+trainingView();
  return modes+(S.job?panel('Решение по заданию',details(S.job),'Событие очереди может существовать без попытки.',button('clear-job','Убрать','close','','small')):'')+
    panel('Журнал звонков',S.attempts.length?table(['Контакт','Начало','Окончание','Статус','Материалы',''],S.attempts.map(a=>[esc(who(a)),
      esc(date(a.started_at)),esc(date(a.ended_at)),stage(a.status),esc(recordingNames[a.recording_state]||'Материал недоступен'),`<div class="actions">${button('attempt','Открыть','',a.attempt_id,'small')}
      ${S.selected.length===1&&S.selected[0].attempt_id!==a.attempt_id?button('compare','Сравнить','',a.attempt_id,'small'):''}</div>`])):
      empty('Нет попыток','Здесь появятся записи, реплики и источники цифр.','','time'),
      'Откройте одну попытку, затем выберите вторую для сравнения.',S.contact?button('all-calls','Все звонки'):'')+
    `<div id="tracks" class="${S.selected.length===2?'compare':''}">${S.selected.map(trackView).join('')}</div>`;
}


const firstTab=page=>['dialogue','queue','board','journal'][page];
async function loadPage() {
  if(!S.c)return;
  if(S.page===0&&S.tab==='knowledge'){
    const data=await api(campaign('/knowledge'));
    S.docs=data.documents;S.c.knowledge_version=data.version;
  }
  if(S.page===1)await loadQueue();
  if(S.page===2)await getResults();
  if(S.page===3)S.attempts=(await api(campaign('/attempts')+(S.contact?'?contact_id='+enc(S.contact):''))).rows;
}
function closeTree(){
  $('#sidebar').classList.remove('show'); $('.toggle').setAttribute('aria-expanded','false');
}
async function navigate(change) {
  const prior={...S};
  try{
    await change();
    await loadPage();
    render(); closeTree();
    $('#content').focus({preventScroll:true});
    window.scrollTo(0,0);
  }catch(err){
    Object.assign(S,prior);
    throw err;
  }
}
async function reload(mid,cid,page=S.page,tab=firstTab(page)){
  if(priceGrant)await revokePrices(false);
  return navigate(async()=>{
    const tree=await api('/tree');
    const manager=cid?tree.managers.find(m=>m.campaigns.some(c=>c.id===cid)):
      mid?tree.managers.find(m=>m.id===mid):tree.managers[0];
    if((mid||cid)&&!manager)throw Error('Эта кампания или профиль недоступны. Выберите другой объект.');
    const selected=cid||(!mid&&manager?.campaigns[0]?.id);
    const c=selected?await api('/campaigns/'+enc(selected)):null;
    if(c&&(c.id!==selected||c.manager_id!==manager.id))throw Error('Сервер вернул другую кампанию.');
    Object.assign(S,{tree,manager,c,p:structuredClone(c?.profile||manager?.profile||{}),page,
      tab:c?tab:'profile',dirty:false,session:null,rental:null,rehearsal:false,trainings:[],history:[],docs:[],example:structuredClone(c?.sample||{}),
      queue:null,run:'',checked:new Set(),filters:{},mode:'board',rows:[],resultSnapshot:null,resultError:null,refusals:[],attempts:[],selected:[],job:null,contact:null,importDraft:null});
    initPairs();
  });
}
function sameCampaign(tab=S.tab){
  return reload(S.manager?.id,S.c?.id,S.page,tab);
}
async function goPage(n) {
  if(!canLeave())return;
  if(!S.c)return reload(S.manager?.id,null,n);
  if(S.dirty)return reload(S.manager.id,S.c.id,n);
  await navigate(()=>Object.assign(S,{page:n,tab:firstTab(n),selected:[],contact:null,job:null}));
}
async function goTab(tab) {
  const switchEditor=['knowledge','simulate'].some(t=>t===S.tab||t===tab)||S.page===1;
  if(S.dirty&&switchEditor){
    if(canLeave())await sameCampaign(tab);
    return;
  }
  if(tab==='knowledge'){
    const docs=await api(campaign('/knowledge'));
    S.docs=docs.documents;S.c.knowledge_version=docs.version;
  }
  S.tab=tab;render();
}
function templateSummary(template){
  if(template==='blank')return '<span class="kicker">С чистого листа</span><p>Создайте свои поля, вопросы и правила. Доступ к справочникам выдаётся в профиле. Укажите его перед добавлением источника.</p>';
  const rental=template==='rental';
  return `<span class="kicker">${rental?'Прокат оборудования':'Закупка сельхозпродукции'}</span>
    <p>${rental?'Отдельные строки для каждой единицы техники. Уточните модель, срок аренды, дату выдачи и доставку.':'По каждой партии можно уточнить культуру, объём, цену, НДС, качество и условия отгрузки.'}</p>
    <p class="hint">${rental?'Правила направят заявку без срока на уточнение. Для выдачи требуется подтвердить наличие.':'Для справочных цен нужен опубликованный прайс. Внешний источник автоматически не подключается.'}</p>`;
}
function templates(){
  dialog('Библиотека шаблонов',`<p>Выберите готовый отраслевой шаблон или создайте менеджера с собственными полями и правилами.</p>
    <div class="template-options">${['agro','rental'].map(k=>`<article>${templateSummary(k)}${button('template-new','Выбрать «'+tpl(k)+'»','plus',k,'small')}</article>`).join('')}</div>
    <div class="row"><div><strong>Свой сценарий</strong><p class="hint">Задайте поля, вопросы и правила с нуля. Доступ к справочникам можно включить в профиле менеджера.</p></div>
      ${button('template-new','Создать с чистого листа','plus','blank','small')}</div>
    <p class="hint">В существующем профиле выберите «Новая кампания», чтобы добавить сценарий другой отрасли. Проверьте права менеджера до публикации.</p>`);
}
function createDialog(mid,chosen){

  if(!canLeave())return;
  const isManager=!mid,command_id=uuid();
  const m=S.tree.managers.find(x=>x.id===mid);
  const initial=chosen||m?.campaigns.at(-1)?.template||(m&&!m.profile.skills.length?'blank':m?.profile.skills.includes('availability')?'rental':'agro');
  dialog(isManager?'Новый ИИ-менеджер':'Новая кампания',
    (m?`<p>Менеджер · ${esc(m.name)}</p>`:'')+input(isManager?'Имя менеджера':'Название кампании','name','','text','required maxlength="120" autofocus')+
    select('Отрасль','template',[['agro','Агро · закупка продукции'],['rental','Прокат · аренда оборудования'],['blank','С чистого листа']],
      initial)+`<div id="template-preview" aria-live="polite">${templateSummary(initial)}</div>`+
    '<p class="hint">Поля и правила можно менять в черновике. Другие кампании сохранят свои настройки и историю.</p>',
    isManager?'Создать менеджера':'Создать кампанию',async data=>{
      const name=data.get('name').trim();
      if(!name)throw Error('Укажите непустое название.');
      const created=await api(isManager?'/managers':'/managers/'+enc(mid)+'/campaigns','POST',{name,template:data.get('template'),command_id});
      await reload(isManager?created.id:mid,isManager?null:created.id,0);
      modal.close();
      flash(isManager?'Менеджер создан':'Черновик кампании создан');
    });
  $('#modal-form [name=template]').onchange=e=>{$('#template-preview').innerHTML=templateSummary(e.target.value);};
}
async function save() {
  const invalid=root.querySelector('[data-bind]:invalid,[data-pair]:invalid');
  if(invalid){invalid.reportValidity();return false;}
  if(!S.c){
    if(S.tree.studio?.tts&&!list(S.tree.studio.voices).includes(S.p.voice))throw Error('Выберите голос из подключённых к серверу.');
    await api('/managers/'+enc(S.manager.id),'PUT',{version:S.manager.version,profile:S.p});
  }else if(S.tab==='knowledge'){
    await api(campaign('/knowledge'),'POST',{version:S.c.knowledge_version,documents:S.docs});
  }else{
    applyPairs();
    await api(campaign(''),'PUT',{version:S.c.version,name:S.c.name,blocks:S.c.blocks});
  }
  S.dirty=false;
  await sameCampaign();
  flash(S.c?(S.tab==='knowledge'?'База знаний сохранена':'Черновик сохранён'):'Профиль сохранён');
  return true;
}
async function reassign(){
  if(S.dirty&&!(await save()))return;
  const {managers}=await api('/tree');
  const alternatives=managers.filter(m=>m.id!==S.manager.id);
  if(!alternatives.length){
    dialog('Смена менеджера','<p>Для смены назначения нужен ещё один профиль. Создайте его в списке менеджеров.</p>');
    return;
  }
  const did=S.c.blocks.delivery.did,skills=[...new Set(S.c.blocks.actions.tools.map(t=>t.skill))];
  const conflicts=m=>[...(!m.profile.dids.includes(did)?['Нет доступа к номеру']:[]),
    ...skills.filter(s=>!m.profile.skills.includes(s)).map(s=>'Нет навыка '+s+' («'+word(s)+'»)')];
  const compatible=alternatives.filter(m=>!conflicts(m).length);
  const explain=`<p>Сейчас кампания назначена менеджеру «${esc(S.manager.name)}». Линия ${esc(S.c.blocks.delivery.line_id)}, номер ${esc(did)}.</p>
    <p>Профиль сменится только после подтверждения публикации. Предыдущие звонки сохранят исходного менеджера.</p>`+
    (S.c.can_reassign===false?'<p>Есть незавершённые проверки или попытки. В предпросмотре можно уточнить причину блокировки.</p>':'');
  const overview=table(['Менеджер','Профиль','Права'],alternatives.map(m=>[esc(m.name),esc(m.version),
    conflicts(m).length?esc(conflicts(m).join(', ')):pill('Подходит','green')]));
  if(!compatible.length)return dialog('Смена менеджера',explain+overview+'<p>Проверьте права других менеджеров либо номер и навыки кампании.</p>');
  dialog('Смена менеджера',explain+overview+select('Новый менеджер','target',compatible.map(m=>[m.id,m.name+' · версия '+m.version])),
    'Проверить публикацию',async data=>{
      const target=compatible.find(m=>m.id===data.get('target'));
      if(!target)throw Error('Выберите совместимый профиль.');
      await publish(target);return false;
    });
}
async function publish(target=null){
  if(S.dirty&&!(await save()))return;
  const keys=fields=>fields.flatMap(f=>[f.key,...list(f.fields).map(c=>f.key+'/'+c.key)]);
  const old=keys(list(S.c.published_fields)),now=keys(S.c.blocks.schema.fields);
  const missing=old.filter(key=>!now.includes(key)),added=now.filter(key=>!old.includes(key));
  if(!missing.length)return previewPublish({},target);
  if(added.length<missing.length)throw Error('Для каждого исчезнувшего поля нужна отдельная замена. Добавьте поля с новыми ключами.');
  dialog('Сопоставление полей','<p>Для каждого прежнего ключа выберите замену в черновике. История сохранит исходный ключ.</p>'+
    missing.map((k,i)=>select('Вместо '+k,'map'+i,[['','Выберите поле'],...added],'','required')).join(''),
    'Проверить публикацию',async data=>{
      const mapping=Object.fromEntries(missing.map((k,i)=>[k,data.get('map'+i)]));
      if(new Set(Object.values(mapping)).size!==missing.length)throw Error('Не назначайте одну замену разным полям.');
      await previewPublish(mapping,target);return false;
    });
}
async function previewPublish(field_mapping,target=null){
  const payload={version:S.c.version,manager_version:target?.version??S.c.manager_version,field_mapping};
  if(target)payload.manager_id=target.id;
  const preview=await api(campaign('/preview'),'POST',payload);
  const review=list(preview.job_review);
  const reviewList=review.map(r=>({...r,reason:word(r.reason),state:word(r.state)}));
  if(preview.blocked)return dialog('Публикация заблокирована',
    '<p>Завершите активные попытки и проверьте спорные задания. Прежняя публикация сохранена.</p>'+details(reviewList));
  if(!preview.token)throw Error('Сервер не подтвердил предпросмотр.');
  const id=uuid(),campaignNames=new Map(S.tree.managers.flatMap(m=>[[m.id,m.name],...m.campaigns.map(c=>[c.id,c.name])]));
  const namesById=key=>campaignNames.get(key)||key;
  const groups=(data,title)=>`<h3>${title}</h3>`+
    Object.entries(data||{}).map(([k,v])=>`<details><summary>${esc(namesById(k))}</summary>${details(v)}</details>`).join('');
  dialog('Публикация кампании',`<p>«${esc(S.c.name)}» · черновик ${esc(S.c.version)} · профиль ${esc(payload.manager_version)}</p>
    ${target?`<p><strong>${esc(S.manager.name)} → ${esc(target.name)}</strong></p><p>После подтверждения назначение и параметры будут опубликованы вместе.</p>`:''}
    <h3>Затронутые кампании</h3>${details(list(preview.affected).map(namesById))}
    <h3>Затронутые задания</h3>${target&&review.length?'<p>Незавершённые планы будут остановлены и переданы на разбор. Новые задания получит выбранный менеджер.</p>':''}
    ${details(review.length?reviewList:preview.affected_jobs||[])}
    ${groups(preview.diff,'Изменения')}${groups(preview.sources,'Источники настроек')}
    ${groups(preview.effective,'Действующие значения после публикации')}`,'Подтвердить публикацию',async()=>{
      await api(campaign('/publish'),'POST',{token:preview.token,command_id:id});
      modal.close();await sameCampaign();flash('Кампания опубликована');
    });
}
function newField() {
  return {key:'',label:'',type:'string',required_before_call:false,ask_in_call:false,required_for_completion:false};
}
function editView(focusPath){
  markDirty(!S.c?'profile':S.tab==='knowledge'?'knowledge':'campaign');
  render();
  if(focusPath){
    const target=[...root.querySelectorAll('[data-bind]')].find(x=>x.dataset.bind===focusPath);
    if(target){target.focus({preventScroll:true});target.scrollIntoView({block:'center'});}
  }
}
function deleteAt(path) {
  const i=path.lastIndexOf('.');
  get(path.slice(0,i)).splice(Number(path.slice(i+1)),1);
}
function addRule(key){
  const first=allFields().find(([k])=>k);
  if(!first)throw Error('Сначала добавьте поле карточки и укажите ключ.');
  const f=S.c.blocks.funnel;
  const rule={rule_id:'',when:{field:first[0],op:ops(first[0]).at(-1)}};
  if(key==='rules')rule.stage=f.stages[0];else rule.next_action='manager_review';
  (f[key]??=[]).push(rule);
  editView('c.blocks.funnel.'+key+'.'+(f[key].length-1)+'.rule_id');
}
function addTool(){
  const index=S.c.blocks.actions.tools.length;
  S.c.blocks.actions.tools.push({id:'',skill:S.p.skills[0]||'',kind:'rest',mode:'read',method:'GET',url:'',
    secret_ref:'',inputs:[],params:{},result_paths:{},success_status:'',consent_required:false,retry_policy:'none',
    idempotency_header:null,conflict_policy:'stop'});
  const p='c.blocks.actions.tools.'+index;
  S.pairs[p+'.params']=[];S.pairs[p+'.result_paths']=[['status','']];
  editView(p+'.id');
}
function deleteTool(i){
  if(!confirm('Удалить инструмент из черновика?'))return;
  const old=S.pairs;
  S.c.blocks.actions.tools.splice(i,1);
  S.pairs=Object.fromEntries(Object.entries(old).filter(([k])=>!k.startsWith('c.blocks.actions.tools.')));
  S.c.blocks.actions.tools.forEach((tool,n)=>{
    if(!("id" in tool))return;
    for(const key of pairKeys(tool))S.pairs[`c.blocks.actions.tools.${n}.${key}`]=old[`c.blocks.actions.tools.${n>=i?n+1:n}.${key}`];
  });
  editView();
}
async function download(format){
  const snapshot=S.resultSnapshot;
  if(S.page!==2||S.resultError||!snapshot||snapshot.cid!==S.c.id||!['json','csv'].includes(format)||filterChanged())
    throw Error('Перед выгрузкой обновите результаты и примените фильтры.');
  const filter=new URLSearchParams({format,snapshot_version:snapshot.version});
  const blob=await api(campaign('/export?'+filter),'GET',undefined,true);
  if(!blob.size)throw Error('Сервер вернул пустой файл.');
  const url=URL.createObjectURL(blob),a=document.createElement('a');
  a.href=url;a.download='agrobot-'+S.c.id+'.'+(format==='csv'?'zip':'json');a.click();
  setTimeout(()=>URL.revokeObjectURL(url),60000);
}
async function openAttempt(id,compare=false) {
  const record=await api(campaign('/attempts/'+enc(id)));
  if(record.campaign_id!==S.c.id||record.attempt_id!==id)throw Error('Попытка принадлежит другой кампании.');
  if(modal.open)modal.close();
  if(S.page!==3)await navigate(()=>Object.assign(S,{page:3,tab:'journal',contact:null,job:null}));
  S.selected=compare?[S.selected[0],record]:[record];render();$('#tracks').scrollIntoView({block:'start'});
}
async function seeSource(aid,sid){
  const evidence=await api(campaign(`/attempts/${enc(aid)}/sources/${enc(sid)}`));
  if(evidence.campaign_id!==S.c.id||evidence.attempt_id!==aid)throw Error('Источник относится к другой попытке.');
  const lines=evidence.utterance?[evidence.utterance]:list(evidence.utterances);
  const links=lines.map(u=>button('show-quote','К реплике · '+duration(u.start_ms),'wave',JSON.stringify([aid,u.utterance_id]),'small'));
  dialog('Источник · '+sid,'<div class="actions">'+links.join('')+button('attempt','Открыть попытку','time',aid)+'</div>'+details(evidence));
}
function changeData(input) {
  const {bind:path,kind,array,pair,index,column,contact}=input.dataset;
  if(contact!==undefined){
    const c=S.queue.contacts.find(v=>String(v.contact_id)===contact);
    if(c&&!c.blocked){if(input.checked)S.checked.add(c.contact_id);else S.checked.delete(c.contact_id);}
    const all=$('#check-all');
    if(all)all.checked=S.queue.contacts.every(v=>v.blocked||S.checked.has(v.contact_id));
    return;
  }
  if(!path&&!array&&!pair)return;
  input.removeAttribute('aria-invalid');
  markDirty(!S.c?'profile':S.tab==='knowledge'?'knowledge':'campaign');
  if(array){
    const value=array.endsWith('.days')?Number(input.value):input.value;
    const values=get(array).filter(v=>v!==value);
    if(input.checked)values.push(value);
    set(array,values);
    if(array==='p.dids'){
      if(!values.includes(S.p.default_did))S.p.default_did=values[0]||'';
      render();
    }
    return;
  }
  if(pair){S.pairs[pair][index][column]=input.value;return;}
  const val=kind==='check'?input.checked:kind==='number'?input.value===''?null:Number(input.value):
    kind==='list'?input.value.split(',').map(x=>x.trim()).filter(Boolean):input.value;
  const parent=get(path.slice(0,path.lastIndexOf('.')));
  if(path.endsWith('.when.value')&&['true','false'].includes(val)
      && allFields().find(([k])=>k===parent.field)?.[1].type==='boolean')set(path,val==='true');
  else set(path,val);
  if(['question','readback','unit_aliases','branch_values','confirmation','busy_rule_id','positions_field','option_id'].includes(path.split('.').at(-1))&&(!val||!val.length))delete parent[path.split('.').at(-1)];
  if(path.endsWith('.lookup.table')){
    if(!val){delete parent.table;delete parent.columns;}else parent.columns??=[];
    render();
  }else if(path.endsWith('.confirmation')){
    if(val==='none')delete parent.readback;
    render();
  }else if(path.endsWith('.type')){
    if(val!=='number')delete parent.unit_aliases;
    if(val!=='string')delete parent.branch_values;
    if(val==='array<object>')for(const k of ['question','confirmation','unit','readback'])delete parent[k];
    if(val==='enum')parent.options??=[];else delete parent.options;
    if(val==='array<object>')parent.fields??=[];else delete parent.fields;
    render();
  }else if(path.endsWith('.mode')){
    const write=val==='write';
    if(write&&parent.lookup){
      delete parent.lookup;
      for(const name of Object.keys(S.pairs))if(name.startsWith(path.slice(0,-5)+'.lookup.'))delete S.pairs[name];
    }
    Object.assign(parent,{method:write?'POST':'GET',consent_required:write,idempotency_header:write?'Idempotency-Key':null,retry_policy:'none'});
    const values=S.pairs[path.slice(0,-5)+'.result_paths'];
    if(write&&!values.some(v=>v[0]==='external_id'))values.push(['external_id','']);
    if(!write)delete parent.verification;
    render();
  }else if(path.endsWith('.when.op')||path.endsWith('.when.field')){
    if(path.endsWith('.field'))parent.op=ops(val).at(-1);
    if(parent.op!=='eq')delete parent.value;
    else{
      const f=allFields().find(([k])=>k===parent.field)?.[1];
      parent.value=f?.type==='boolean'?true:f?.type==='enum'?f.options[0]:f?.type==='number'?null:'';
    }
    render();
  }
}
async function handle(act,id) {
  if(act.startsWith('training-'))return trainingAction(act,id);
  switch(act){
    case 'journal-mode':return id==='training'?trainingPage():goPage(3);
    case 'tree':$('.toggle').setAttribute('aria-expanded',String($('#sidebar').classList.toggle('show')));return;
    case 'close':modal.close();return;
    case 'refresh':{
      if(!canLeave())return;
      if(S.c&&S.page===3&&S.tab==='training')return trainingPage(S.session?.session_id);
      if(S.c&&S.page===3){
        const records=await Promise.all(S.selected.map(a=>api(campaign('/attempts/'+enc(a.attempt_id)))));
        await loadPage();
        S.selected=records;
        render();return;
      }
      if(S.c&&S.page===2){await getResults();render();return;}
      if(S.c&&S.page===1&&!S.dirty&&S.tab!=='delivery'){await loadQueue();render();return;}
      await sameCampaign();return;
    }
    case 'page':if(S.tree)await goPage(Number(id));return;
    case 'manager':if(canLeave())await reload(id,null,0);return;
    case 'campaign':if(canLeave())await reload(null,id,S.page);return;
    case 'templates':return templates();
    case 'template-new':return createDialog(undefined,id);
    case 'new-manager':return createDialog();
    case 'new-campaign':return createDialog(id);
    case 'restore-draft':{
      if(S.dirty)throw Error('Сначала сохраните черновик.');
      if(!confirm(id==='agro-migration'?'Дополнить черновик полями сверки прежнего шаблона?':'Заменить черновик и справочники кампании выбранной версией?'))return;
      await api(campaign('/restore-draft'),'POST',{version:S.c.version,knowledge_version:S.c.knowledge_version,
        target:id==='agro-migration'?id:Number(id)});
      await sameCampaign();flash('Черновик подготовлен. Проверьте и опубликуйте его.');return;
    }
    case 'save':return save();
    case 'publish':return publish();
    case 'reassign':return reassign();
    case 'tab':return goTab(id);
    case 'add-pair':S.pairs[id].push(['','']);return editView();
    case 'remove-pair':{const [key,index]=id.split(':');S.pairs[key].splice(Number(index),1);return editView();}
    case 'remove':
      if(confirm('Удалить запись? Изменение вступит в силу после сохранения.')){deleteAt(id);editView();}
      return;
    case 'add-field':get(id).push(newField());return editView(id+'.'+(get(id).length-1)+'.label');
    case 'delete-field':{
      const f=get(id),parent=id.split('.fields.').length>2?get(id.split('.fields.').slice(0,-1).join('.fields.')):null;
      const key=parent?parent.key+'.'+f.key:f.key;
      const deps=Object.entries(S.c.dependencies||{}).filter(([k])=>k===key||k.startsWith(key+'.')).flatMap(([,links])=>links);
      dialog('Удаление поля',`<p>Удалить «${esc(f.label||f.key)}» из черновика?</p>
        <h3>Зависимости</h3>${details(deps)}<p>Перед публикацией проверьте все связанные правила и инструменты.</p>`,
        'Удалить поле',()=>{deleteAt(id);editView();});return;
    }
    case 'add-stage':S.c.blocks.funnel.stages.push('');return editView();
    case 'move-stage':{
      const a=S.c.blocks.funnel.stages,i=Number(id);[a[i-1],a[i]]=[a[i],a[i-1]];return editView();
    }
    case 'add-rule':return addRule(id);
    case 'add-tool':return addTool();
    case 'add-knowledge-tool':{
      const index=S.c.blocks.actions.tools.length;
      S.c.blocks.actions.tools.push({id:'',skill:S.p.skills[0]||'',kind:'knowledge',mode:'read',inputs:[],
        lookup:{source_id:'',match:{},speak:{},types:{}}});
      for(const k of ['match','speak','types'])S.pairs[`c.blocks.actions.tools.${index}.lookup.${k}`]=[];
      return editView('c.blocks.actions.tools.'+index+'.id');
    }
    case 'lookup-on':case 'lookup-off':{
      const t=S.c.blocks.actions.tools[id];
      if(act==='lookup-on')t.lookup={match:{},speak:{},types:{}};else delete t.lookup;
      for(const k of ['match','speak','types']){
        const path=`c.blocks.actions.tools.${id}.lookup.${k}`;
        if(t.lookup)S.pairs[path]=[];else delete S.pairs[path];
      }
      return editView();
    }
    case 'time-on':case 'time-off':{
      const lookup=S.c.blocks.actions.tools[id].lookup;
      if(act==='time-on')lookup.time={date:'',timezone:'',start:''};else delete lookup.time;
      return editView();
    }
    case 'delete-tool':return deleteTool(Number(id));
    case 'add-doc':S.docs.push({id:'',format:'md',content:'',commercial:false});return editView('docs.'+(S.docs.length-1)+'.id');
    case 'sample-add':case 'sample-delete':{
      const [i,j]=id.split(':');
      const f=publishedFields()[i];readSample();
      if(act==='sample-add')S.example[f.key].push({item_id:uuid()});
      else S.example[f.key].splice(j,1);
      return render();
    }
    case 'stock-new':return stockEditor();
    case 'stock-add':return addStockLine();
    case 'stock-remove':{
      const area=$('#stock-list');
      if(!area||area.children.length<=1)throw Error('Нужна хотя бы одна модель.');
      Array.from(area.children).find(el=>el.dataset.row===id)?.remove();return;
    }
    case 'rehearsal':return switchRehearsal();
    case 'scenario-input':{
      if(!S.rehearsal||!Object.hasOwn(scenarioQuestions,id))return;
      const input=$('#dialogue-form textarea');
      if(input.value.trim()&&!confirm('Заменить текущую реплику выбранным вопросом?'))return;
      $('#recognized').replaceChildren();input.value=scenarioQuestions[id];input.focus();return;
    }
    case 'stock-journal':return stockJournal();
    case 'price-preview':return previewPrices();
    case 'price-reset':await revokePrices();flash('Разрешение на цены отозвано');return;
    case 'speak-answer':return previewVoice(S.history[id].assistant,S.history[id]);
    case 'clear-history':await revokePrices();updateRental(null);S.history=[];$('#conversation').replaceChildren();$('#recognized').replaceChildren();
      $('#dialogue-form').reset();releasePreview();$('#preview-audio').replaceChildren();return;
    case 'import':return importBox();
    case 'start':return startDialog();
    case 'active-run':S.run=id;await loadQueue();S.tab='queue';return render();
    case 'pause':case 'resume':return pauseDialog(act);
    case 'cancel-slot':{
      const job=S.queue.jobs[id];
      const kind=cancellation(job);
      if(!kind)throw Error('Это задание больше нельзя отменить. Обновите очередь.');
      const label=kind==='cancel_slot'?'Отменить обещанный звонок':'Отменить задание';
      dialog(label+'?',details(job),label,()=>command(kind,{job_id:job.job_id}));return;
    }
    case 'limit':{
      const r=S.queue.resources[id];
      dialog('Лимит ресурса',`<p>${esc(word(r.kind||r.resource_key))} · занято ${esc(r.used)}</p>`+input('Новый предел','limit',r.limit,'number','min="1" step="1" required'),
        'Сохранить',data=>command('set_limit',{resource_key:r.resource_key,resource_version:r.version,limit:Number(data.get('limit'))}));return;
    }
    case 'job':{
      const job=S.queue.jobs[id];
      await navigate(()=>Object.assign(S,{page:3,job,contact:job.contact_id,selected:[]}));return;
    }
    case 'clear-job':S.job=null;return render();
    case 'mode':S.mode=id;return render();
    case 'retry-results':case 'reset-filters':await getResults({});return render();
    case 'export':return download(id);
    case 'result':return resultDetails(S.rows[id],'Карточка · '+who(S.rows[id]));
    case 'refusal':return resultDetails(S.refusals[id],'Отказ · '+who(S.refusals[id]));
    case 'contact-history':case 'all-calls':
      if(modal.open)modal.close();
      return navigate(()=>Object.assign(S,{page:3,contact:act==='all-calls'?id:null,selected:[],job:null}));
    case 'attempt':case 'compare':return openAttempt(id,act==='compare');
    case 'unselect':S.selected.splice(Number(id),1);return render();
    case 'fact-source':return seeSource(...JSON.parse(id));
    case 'show-quote':{
      const [aid,uid]=JSON.parse(id);
      let n=S.selected.findIndex(a=>a.attempt_id===aid);
      if(n===-1){await openAttempt(aid);n=0;}
      if(modal.open)modal.close();
      const index=S.selected[n].utterances.findIndex(u=>u.utterance_id===uid);
      const line=$('#line-'+n+'-'+index);
      if(!line)throw Error('Реплика недоступна в этой версии расшифровки.');
      line.focus({preventScroll:true});line.scrollIntoView({block:'center'});
      const seek=line.querySelector('[data-act=seek]:enabled');
      if(seek)return handle('seek',seek.dataset.id);
      flash('Реплика найдена. Запись недоступна.');return;
    }
    case 'source':{
      const [n,i]=id.split(':'),a=S.selected[n];return seeSource(a.attempt_id,a.sources[i].source_id);
    }
    case 'seek':{
      const [n,i,ms]=id.split(':').map(Number),audio=$('#audio-'+n+'-'+i);
      if(!audio)throw Error('Дорожка недоступна.');
      for(const player of document.querySelectorAll('audio'))player.pause();
      audio.currentTime=Math.max(0,ms/1000);
      try{await audio.play();}catch{throw Error('Не удалось воспроизвести запись.');}return;
    }
  }
}
document.addEventListener('click',e=>{
  const btn=e.target.closest('button[data-act]');
  if(btn?.dataset.act==='cancel-dialogue'){cancelTurn();return;}
  if(btn)task(()=>handle(btn.dataset.act,btn.dataset.id));
});
document.addEventListener('input',e=>{
  if(e.target.closest('#filters')){
    const changed=filterChanged();
    for(const b of root.querySelectorAll('[data-act=export]'))b.disabled=changed;
    if($('#unapplied-filters'))$('#unapplied-filters').hidden=!changed;
  }
  if(e.target.closest('#dialogue-form textarea')&&$('#accept-transcript'))$('#accept-transcript').checked=false;
  if(e.target.name==='stale_seconds'&&$('#heartbeat'))$('#heartbeat').hidden=Number(e.target.value)>10;
  if(e.target.matches('[data-bind],[data-array],[data-contact],[data-pair]')){
    try{changeData(e.target);}catch(error){report(error);}
  }
});
document.addEventListener('change',e=>{
  const el=e.target;
  if(el.id==='check-all'){
    S.checked=new Set(el.checked?S.queue.contacts.filter(c=>!c.blocked).map(c=>c.contact_id):[]);
    for(const checkbox of document.querySelectorAll('[data-contact]:enabled'))checkbox.checked=el.checked;
  }
  if(el.id==='run-picker')task(async()=>{S.run=el.value;await loadQueue();render();});
  if(el.type!=='file'||!el.files.length)return;
  task(async()=>{
    const file=el.files[0];
    if(el.id==='studio-wav'){el.value='';return transcribe(file);}
    if(file.size>3000000)throw Error('Файл больше 3 МБ. Разделите его на части.');
    const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    if(el.id==='contact-file'){
      const form=$('#modal-form').elements;
      form.text.value=text;form.source.value=file.name.toLowerCase().endsWith('.tsv')?'paste':'csv';
    }else{
      const format=file.name.split('.').at(-1).toLowerCase();
      if(!['csv','json','md','txt'].includes(format))throw Error('Выберите CSV, JSON, TXT или Markdown.');
      S.docs.push({id:file.name.replace(/\.[^.]+$/,''),format,content:text,commercial:false});editView();
    }
  });
});
root.addEventListener('submit',e=>{
  e.preventDefault();
  const data=Object.fromEntries(new FormData(e.target));
  task(async()=>{
    if(e.target.id==='training-turn')return trainingTurn(data.text);
    if(e.target.id==='voice-form')return previewVoice(data.text.trim());
    if(e.target.id==='dialogue-form')return sendTurn(data.text);
    if(e.target.id==='filters'){await getResults(data);render();}
    if(e.target.id==='timing'){
      const values=Object.fromEntries(Object.entries(data).map(([k,v])=>[k,Number(v)]));
      if(!confirm('Применить интервалы ко всем кампаниям владельца?'))return;
      await api(campaign('/time'),'POST',{version:S.queue.time.version,values});
      await loadQueue();render();flash('Интервалы сохранены');
    }
    if(e.target.id==='sample-form'){
      const result=await api(campaign('/simulate'),'POST',{card:readSample(),failures:Number(data.failures)});
      $('#simulation').innerHTML='<h3>Решение по карточке</h3>'+details(result);
    }
    if(e.target.id==='search-doc'){
      const result=await api(campaign('/knowledge/search'),'POST',{query:data.query,commercial:!!data.source,...(data.source?{source_id:data.source}:{})});
      $('#matches').innerHTML='<h3>Результаты поиска</h3>'+details(result.rows);
    }
  });
});
document.addEventListener('play',e=>{
  if(e.target instanceof HTMLAudioElement)for(const player of document.querySelectorAll('audio')){
    if(player!==e.target)player.pause();
  }
},true);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!modal.open)closeTree();});
window.addEventListener('pagehide',()=>{
  const approved=forgetPrices();
  const headers={'Content-Type':'application/json'};
  if(approved||currentTurn){
    headers['X-CSRF-Token']=S.tree.csrf;
    headers['X-Studio-Session']=studioSession;
  }
  if(approved)fetch('/api/campaigns/'+enc(approved.campaign_id)+'/prices/revoke',{method:'POST',keepalive:true,mode:'same-origin',redirect:'error',
    headers,
    body:JSON.stringify({price_approval:approved.price_approval})}).catch(()=>{});
  S.history=[];S.rental=null;$('#rental-card')?.replaceChildren();releasePreview();
  $('#conversation')?.replaceChildren();$('#recognized')?.replaceChildren();
  if(!currentTurn)return;
  currentTurn.discard=true;
  fetch('/api'+campaign('/dialogue/cancel'),{method:'POST',keepalive:true,mode:'same-origin',redirect:'error',
    headers,
    body:JSON.stringify({request_id:currentTurn.request_id})}).catch(()=>{});
});
window.addEventListener('beforeunload',event=>{
  if(S.dirty){event.preventDefault();event.returnValue='';}
});
task(()=>reload(query.get('manager'),query.get('campaign')));
