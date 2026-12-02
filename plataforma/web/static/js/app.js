// Mapas de status compartilhados pelas pills do painel (classe visual por valor).
const MAPAS = {
  nota: {autorizada: 'ok', cancelada: 'err', substituida: 'warn'},
  evento: {aplicado: 'ok', pendente: 'warn', ignorado: ''},
  tarefa: {concluida: 'ok', erro: 'err', cancelada: 'warn', executando: 'warn', pendente: ''},
  tarefa_rotulo: {sync_carteira: 'Sincronizar carteira', sync_empresa: 'Sincronizar empresa', sync_selecao: 'Sincronizar empresas selecionadas', reindex: 'Reconstruir índice', doctor: 'Verificar conexões', danfse_lote: 'DANFSe em lote', importar_pessoas: 'Importar pessoas do histórico'},
  emissao: {autorizada: 'ok', simulada: 'ok', rejeitada: 'err', erro: 'err', reconciliando: 'warn', processando: 'warn', enviando: 'warn', assinando: 'warn', rascunho: '', na_fila: ''},
};

// Estado do shell (base.html): menu móvel (off-canvas) e menu lateral recolhido no desktop.
// O estado recolhido fica em localStorage e é aplicado ao <html> antes da pintura (script no <head>).
function shell() {
  return {
    menuAberto: false,
    recolhido: document.documentElement.classList.contains('menu-recolhido'),
    alternarMenu() {
      this.recolhido = !this.recolhido;
      const html = document.documentElement;
      html.classList.add('menu-animado');   // a transição só existe depois do 1º clique (nunca no carregamento)
      html.classList.toggle('menu-recolhido', this.recolhido);
      try { localStorage.setItem('nfse.menu', this.recolhido ? 'recolhido' : 'aberto'); } catch (e) { /* sem storage */ }
    },
  };
}

// Helpers globais do painel: chamada à API JSON (com o header que a guarda CSRF exige),
// toasts e formatação pt-BR.
async function api(url, opts = {}) {
  const headers = { 'X-Requested-With': 'fetch', ...(opts.headers || {}) };
  let body = opts.body;
  if (body && !(body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(body);
  }
  const r = await fetch(url, { ...opts, headers, body, credentials: 'same-origin' });
  if (r.status === 401 && !url.startsWith('/api/auth/login')) {
    location.href = '/login?next=' + encodeURIComponent(location.pathname);
    throw new Error('Sessão expirada');
  }
  const ct = r.headers.get('content-type') || '';
  const dados = ct.includes('application/json') ? await r.json() : await r.text();
  if (!r.ok) {
    const det = dados && dados.detail;
    const erro = new Error(typeof det === 'string' ? det : (Array.isArray(det) ? det.map(d => d.msg).join('; ') : (det?.mensagem || r.statusText)));
    erro.status = r.status;
    erro.detalhes = det;
    throw erro;
  }
  return dados;
}

function toast(texto, tipo = 'ok') {
  const el = document.getElementById('msg');
  if (!el) { alert(texto); return; }
  el.textContent = texto;
  el.className = 'toast ' + tipo;
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.hidden = true; }, tipo === 'err' ? 7000 : 3500);
}

async function sair() {
  try { await api('/api/auth/logout', { method: 'POST' }); } catch (e) { /* já sem sessão */ }
  location.href = '/login';
}

// Modal de confirmação/entrada (substitui confirm()/prompt()). Usa o <dialog id="dialogo"> do base.html.
//   await confirmar({titulo, texto, perigoso, rotuloOk}) -> true | null
//   await pedirCampo({titulo, texto, campo:{rotulo, tipo, minlength}, rotuloOk}) -> string | null
function dialogo() {
  return {
    titulo: '', texto: '', campo: null, perigoso: false, rotuloOk: 'Confirmar', valor: '', _r: null,
    abrir(o) {
      Object.assign(this, { titulo: '', texto: '', campo: null, perigoso: false, rotuloOk: 'Confirmar', valor: '' }, o);
      // $root é sempre o <dialog> (a raiz do x-data); $el varia conforme o
      // elemento que disparou o evento — no submit do form, $el é o <form>,
      // e era por isso que o modal resolvia a promessa mas não fechava.
      this.$root.showModal();
      this.$nextTick(() => { const c = this.$refs.campo; if (c) c.focus(); });
      return new Promise(r => { this._r = r; });
    },
    resolver(v) { if (this.$root.open) this.$root.close(); const r = this._r; this._r = null; if (r) r(v); },
  };
}
function confirmar(o) {
  const el = document.getElementById('dialogo');
  if (!el || !window.Alpine) return Promise.resolve(confirm(o.texto || o.titulo) ? true : null);
  return Alpine.$data(el).abrir(o);
}
function pedirCampo(o) {
  const el = document.getElementById('dialogo');
  if (!el || !window.Alpine) { const v = prompt(o.texto || o.titulo); return Promise.resolve(v || null); }
  return Alpine.$data(el).abrir({ ...o, campo: o.campo || { rotulo: 'Valor', tipo: 'text' } });
}

function fmtDataHora(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
}
function fmtData(iso) {
  if (!iso) return '';
  const [a, m, d] = iso.slice(0, 10).split('-');
  return `${d}-${m}-${a}`;
}
function fmtMoeda(v) {
  return Number(v || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}
function fmtCnpj(c) {
  return c ? c.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, '$1.$2.$3/$4-$5') : '';
}

/* ---------------------------------------------------------------------------
   x-moeda — máscara decimal pt-BR para campos de dinheiro e percentual.

   O usuário digita só dígitos e o campo mostra "1.234,56"; o modelo Alpine
   continua recebendo Number, que é o que a API espera. Os centavos entram da
   direita para a esquerda, como em caixa registradora, então não há ponto nem
   vírgula para acertar na hora de digitar.

       <input x-moeda="p.valores.valor_servico">        2 casas (dinheiro)
       <input x-moeda.4="p.tributacao.aliquota">        4 casas (percentual)

   Vazio é mantido como vazio (e não como zero): campo opcional em branco não
   deve virar 0,00 na DPS.
--------------------------------------------------------------------------- */
function _numeroBR(valor, casas) {
  return Number(valor).toLocaleString('pt-BR', { minimumFractionDigits: casas,
                                                 maximumFractionDigits: casas });
}
function _digitosParaNumero(texto, casas) {
  const d = String(texto).replace(/\D/g, '').replace(/^0+(?=\d)/, '');
  return d ? Number(d) / Math.pow(10, casas) : null;
}
document.addEventListener('alpine:init', () => {
  Alpine.directive('moeda', (el, { expression, modifiers }, { evaluate, evaluateLater, effect, cleanup }) => {
    const casas = Number(modifiers[0]) || 2;
    const ler = evaluateLater(expression);
    let editando = false;

    el.setAttribute('inputmode', 'numeric');
    el.type = 'text';

    // modelo → tela (não mexe enquanto o campo está sendo digitado)
    effect(() => ler(v => {
      if (editando) return;
      el.value = (v === null || v === undefined || v === '') ? '' : _numeroBR(v, casas);
    }));

    // tela → modelo, reposicionando o cursor no fim (a máscara cresce à direita)
    const aoDigitar = () => {
      editando = true;
      const n = _digitosParaNumero(el.value, casas);
      el.value = n === null ? '' : _numeroBR(n, casas);
      el.setSelectionRange(el.value.length, el.value.length);
      evaluate(`${expression} = ${n === null ? 'null' : n}`);
      editando = false;
    };
    const aoSair = () => { editando = false; ler(v => {
      el.value = (v === null || v === undefined || v === '') ? '' : _numeroBR(v, casas);
    }); };

    el.addEventListener('input', aoDigitar);
    el.addEventListener('blur', aoSair);
    cleanup(() => { el.removeEventListener('input', aoDigitar); el.removeEventListener('blur', aoSair); });
  });
});

/* ---------------------------------------------------------------------------
   Endereço: CEP → campos, e município pesquisável pelo nome.

   preencherEndereco(obj, dados, prefixo): aplica o retorno de /api/consultas/cep
   ao objeto do formulário. Logradouro e bairro só quando vierem preenchidos (CEP
   "geral" de cidade vem sem eles); código IBGE, nome do município e UF só quando o
   objeto tem a chave (o endereço da DPS tem só o código; a empresa tem os três).
   Número e complemento nunca são tocados — é o que sobra para digitar.
--------------------------------------------------------------------------- */
function preencherEndereco(obj, dados, prefixo = '') {
  for (const k of ['logradouro', 'bairro']) if (dados[k]) obj[prefixo + k] = dados[k];
  for (const k of ['codigo_municipio', 'municipio', 'uf']) if ((prefixo + k) in obj && dados[k]) obj[prefixo + k] = dados[k];
  return dados.codigo_municipio || null;
}
const _municipios = new Map();   // código → Promise<{codigo, nome, uf, rotulo} | null>
function municipioPorCodigo(codigo) {
  if (!_municipios.has(codigo)) _municipios.set(codigo, api('/api/consultas/municipios/' + codigo).catch(() => null));
  return _municipios.get(codigo);
}
document.addEventListener('alpine:init', () => {
  // x-cep="objeto" (ou x-cep:prefixo_="objeto" para chaves planas): ao completar 8 dígitos
  // consulta o CEP, preenche o endereço e leva o foco ao número.
  Alpine.directive('cep', (el, { expression, value }, { evaluate, cleanup }) => {
    const prefixo = value || '';
    let ultimo = '';
    const consultar = async () => {
      const cep = (el.value || '').replace(/\D/g, '');
      if (cep.length !== 8 || cep === ultimo) return;
      ultimo = cep;
      const obj = evaluate(expression);
      if (!obj) return;
      try {
        const d = await api('/api/consultas/cep/' + cep);
        const ibge = preencherEndereco(obj, d, prefixo);
        const bloco = el.closest('.grid') || el.form || document;
        if (!ibge && ((prefixo + 'codigo_municipio') in obj)) {
          toast('CEP sem código IBGE na base; escolha o município pelo nome', 'err');
          const m = bloco.querySelector('[x-municipio]'); if (m) m.focus();
          return;
        }
        const numero = bloco.querySelector('[x-model$=".numero"],[x-model$="_numero"]');
        if (numero) numero.focus();
      } catch (e) { ultimo = ''; toast('CEP: ' + e.message, 'err'); }
    };
    el.addEventListener('input', consultar);
    el.addEventListener('change', consultar);
    cleanup(() => { el.removeEventListener('input', consultar); el.removeEventListener('change', consultar); });
  });

  // x-municipio="expressão do código IBGE": o modelo guarda o código de 7 dígitos; a tela
  // mostra "Nome / UF · código" e deixa procurar pelo nome (sem acento), por código ou
  // por prefixo do código, com lista própria de sugestões (setas, Enter, Escape).
  Alpine.directive('municipio', (el, { expression }, { evaluate, evaluateLater, effect, cleanup }) => {
    const ler = evaluateLater(expression);
    const gravar = (cod) => evaluate(`${expression} = ${JSON.stringify(cod)}`);
    el.setAttribute('autocomplete', 'off'); el.removeAttribute('maxlength'); el.removeAttribute('inputmode');
    const lista = document.createElement('ul'); lista.className = 'sugestoes'; lista.hidden = true;
    el.insertAdjacentElement('afterend', lista);
    let itens = [], ativo = -1, atual = '', timer = null, digitando = false;
    const rotular = (m, cod) => m ? `${m.rotulo} · ${m.codigo}` : cod;
    const mostrarModelo = async () => {
      const cod = String(atual || '').replace(/\D/g, '');
      if (!cod) { el.value = ''; el.classList.remove('invalido'); el.title = ''; return; }
      const m = await municipioPorCodigo(cod);
      if (String(atual || '').replace(/\D/g, '') !== cod || digitando) return;   // mudou enquanto consultava
      el.value = rotular(m, cod);
      el.classList.toggle('invalido', !m);
      el.title = m ? '' : 'código não encontrado na tabela do IBGE';
    };
    effect(() => ler(v => { atual = v == null ? '' : String(v); if (!digitando) mostrarModelo(); }));
    const fechar = () => { lista.hidden = true; lista.innerHTML = ''; itens = []; ativo = -1; };
    const escolher = (m) => {
      digitando = false; gravar(m.codigo); atual = m.codigo;
      el.value = rotular(m, m.codigo); el.classList.remove('invalido'); el.title = ''; fechar();
      el.dispatchEvent(new CustomEvent('municipio-escolhido', { bubbles: true, detail: m }));
    };
    const desenhar = () => {
      lista.innerHTML = '';
      itens.forEach((m, i) => {
        const li = document.createElement('li'); li.textContent = m.rotulo;
        const s = document.createElement('small'); s.textContent = m.codigo; li.appendChild(s);
        if (i === ativo) li.classList.add('ativo');
        li.addEventListener('mousedown', ev => { ev.preventDefault(); escolher(m); });
        lista.appendChild(li);
      });
      lista.style.top = (el.offsetTop + el.offsetHeight + 2) + 'px';
      lista.hidden = !itens.length;
    };
    const buscar = async () => {
      const q = el.value.trim();
      const cod = q.match(/\d{7}/);
      if (cod) { const m = await municipioPorCodigo(cod[0]); if (m) { escolher(m); return; } }
      if (!q) { fechar(); return; }
      try { itens = await api('/api/consultas/municipios?limite=8&q=' + encodeURIComponent(q)); } catch (e) { itens = []; }
      ativo = itens.length ? 0 : -1; desenhar();
    };
    const aoDigitar = () => { digitando = true; clearTimeout(timer); timer = setTimeout(buscar, 200); };
    const aoTecla = (ev) => {
      if (lista.hidden) return;
      if (ev.key === 'ArrowDown') { ativo = Math.min(ativo + 1, itens.length - 1); desenhar(); ev.preventDefault(); }
      else if (ev.key === 'ArrowUp') { ativo = Math.max(ativo - 1, 0); desenhar(); ev.preventDefault(); }
      else if (ev.key === 'Enter') { if (ativo >= 0) { escolher(itens[ativo]); ev.preventDefault(); } }
      else if (ev.key === 'Escape') { fechar(); }
    };
    const aoSair = () => {
      clearTimeout(timer);
      if (!digitando) { fechar(); return; }
      const q = el.value.trim();
      if (!q) { digitando = false; gravar(''); atual = ''; fechar(); return; }
      const exato = itens.find(m => m.nome.localeCompare(q, 'pt', { sensitivity: 'base' }) === 0) || (itens.length === 1 ? itens[0] : null);
      if (exato) { escolher(exato); return; }
      digitando = false; fechar(); mostrarModelo();     // texto sem escolha: volta ao que está no modelo
    };
    el.addEventListener('input', aoDigitar); el.addEventListener('keydown', aoTecla); el.addEventListener('blur', aoSair);
    cleanup(() => { el.removeEventListener('input', aoDigitar); el.removeEventListener('keydown', aoTecla); el.removeEventListener('blur', aoSair); lista.remove(); });
  });
});

/* ---------------------------------------------------------------------------
   Cadastro de pessoas (tomadores, intermediários, destinatários, fornecedores).
   fmtDoc: CPF/CNPJ com máscara. x-pessoa.<papel>="<expressão da empresa>": campo de
   busca no cadastro da empresa; ao escolher, carrega a pessoa e dispara
   `pessoa-escolhida` ({pessoa, tomador}) para o formulário aplicar.
--------------------------------------------------------------------------- */
function fmtDoc(d) {
  const s = String(d || '').replace(/\D/g, '');
  if (s.length === 14) return s.replace(/(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})/, '$1.$2.$3/$4-$5');
  if (s.length === 11) return s.replace(/(\d{3})(\d{3})(\d{3})(\d{2})/, '$1.$2.$3-$4');
  return d || '';
}
document.addEventListener('alpine:init', () => {
  Alpine.directive('pessoa', (el, { expression, modifiers }, { evaluate, cleanup }) => {
    const papel = modifiers[0] || '';
    el.setAttribute('autocomplete', 'off');
    const lista = document.createElement('ul'); lista.className = 'sugestoes'; lista.hidden = true;
    el.insertAdjacentElement('afterend', lista);
    let itens = [], ativo = -1, timer = null;
    const fechar = () => { lista.hidden = true; lista.innerHTML = ''; itens = []; ativo = -1; };
    const escolher = async (m) => {
      fechar(); el.value = '';
      try {
        const pessoa = await api('/api/pessoas/' + m.id);
        el.dispatchEvent(new CustomEvent('pessoa-escolhida', { bubbles: true, detail: { pessoa, tomador: pessoa.tomador_payload } }));
      } catch (e) { toast(e.message, 'err'); }
    };
    const desenhar = () => {
      lista.innerHTML = '';
      itens.forEach((m, i) => {
        const li = document.createElement('li'); li.textContent = m.nome + (m.nome_fantasia ? ' (' + m.nome_fantasia + ')' : '');
        const s = document.createElement('small'); s.textContent = (m.documento ? fmtDoc(m.documento) : (m.nif ? 'NIF ' + m.nif : '')) + (m.papeis.length ? ' · ' + m.papeis.join(', ') : '');
        li.appendChild(s);
        if (i === ativo) li.classList.add('ativo');
        li.addEventListener('mousedown', ev => { ev.preventDefault(); escolher(m); });
        lista.appendChild(li);
      });
      lista.style.top = (el.offsetTop + el.offsetHeight + 2) + 'px';
      lista.hidden = !itens.length;
    };
    const buscar = async () => {
      const empresa = evaluate(expression);
      const q = el.value.trim();
      if (!empresa || !q) { fechar(); return; }
      try { itens = await api('/api/pessoas/sugestoes?empresa_id=' + encodeURIComponent(empresa) + '&papel=' + encodeURIComponent(papel) + '&q=' + encodeURIComponent(q)); }
      catch (e) { itens = []; }
      ativo = itens.length ? 0 : -1; desenhar();
    };
    const aoDigitar = () => { clearTimeout(timer); timer = setTimeout(buscar, 200); };
    const aoTecla = (ev) => {
      if (lista.hidden) return;
      if (ev.key === 'ArrowDown') { ativo = Math.min(ativo + 1, itens.length - 1); desenhar(); ev.preventDefault(); }
      else if (ev.key === 'ArrowUp') { ativo = Math.max(ativo - 1, 0); desenhar(); ev.preventDefault(); }
      else if (ev.key === 'Enter') { if (ativo >= 0) { escolher(itens[ativo]); ev.preventDefault(); } }
      else if (ev.key === 'Escape') { fechar(); }
    };
    const aoSair = () => { clearTimeout(timer); fechar(); };
    el.addEventListener('input', aoDigitar); el.addEventListener('keydown', aoTecla); el.addEventListener('blur', aoSair);
    cleanup(() => { el.removeEventListener('input', aoDigitar); el.removeEventListener('keydown', aoTecla); el.removeEventListener('blur', aoSair); lista.remove(); });
  });
});
