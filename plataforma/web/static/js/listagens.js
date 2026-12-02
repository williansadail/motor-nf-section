// Estado compartilhado das listagens. A página só muda após uma resposta válida.
function estadoListagem() {
  return {lista:[],total:null,limite:25,offset:0,carregandoLista:false,erroLista:'',_listaVersao:0,_consultaLista:null};
}
function limiteListagem(valor) {
  return [10,25,50,100].includes(Number(valor)) ? Number(valor) : 25;
}
function paginasListagem(total,limite,offset) {
  const ultima = Math.max(1,Math.ceil((total || 0)/limite)), atual = Math.floor(offset/limite)+1;
  const numeros = ultima <= 7 ? Array.from({length:ultima},(_,i)=>i+1) : [...new Set([1,atual-1,atual,atual+1,ultima])].filter(p=>p>=1 && p<=ultima).sort((a,b)=>a-b);
  const saida = [];
  for (const n of numeros) {
    const anterior = saida[saida.length-1];
    if (typeof anterior === 'number' && n-anterior > 1) {
      if (n-anterior === 2) saida.push(n-1); else saida.push('…');
    }
    saida.push(n);
  }
  return saida;
}
function posicionarListagem(ancora) {
  if (!ancora) return;
  const tabela = ancora.querySelector('.tabela-wrap');
  if (tabela) tabela.scrollTop = 0;
  ancora.scrollIntoView({block:'start',behavior:'instant'});
  ancora.focus({preventScroll:true});
}
async function consultarListagem(estado,url,campo,filtros={},offset=0,limite=estado.limite,chaves={}) {
  const c = {total:'total',offset:'offset',limite:'limite',...chaves};
  const versao = ++estado._listaVersao, tamanho = limiteListagem(limite);
  let inicio = Math.max(0,Math.floor((Number(offset)||0)/tamanho)*tamanho);
  const consulta = {url,campo,filtros:{...filtros},chaves:c};
  estado._tentativaLista = {...consulta,offset:inicio,limite:tamanho};
  estado.carregandoLista = true; estado.erroLista = '';
  const obter = async () => {
    const p = new URLSearchParams({com_total:'true',limite:tamanho,offset:inicio});
    for (const [k,v] of Object.entries(consulta.filtros)) if (v !== null && v !== undefined) p.set(k,v);
    return api(url+'?'+p);
  };
  try {
    let r = await obter();
    if (versao !== estado._listaVersao) return false;
    if (r.total > 0 && inicio >= r.total) {
      inicio = Math.floor((r.total-1)/tamanho)*tamanho;
      r = await obter();
      if (versao !== estado._listaVersao) return false;
    }
    estado.lista = r[campo]; estado[c.total] = r.total;
    estado[c.offset] = r.total ? inicio : 0; estado[c.limite] = tamanho;
    estado._consultaLista = consulta;
    return true;
  } catch (e) {
    if (versao === estado._listaVersao) estado.erroLista = 'Não foi possível atualizar a lista. '+(estado[c.total] !== null ? 'Os resultados anteriores foram mantidos. ' : '')+e.message;
    return false;
  } finally { if (versao === estado._listaVersao) estado.carregandoLista = false; }
}
async function mudarPaginaListagem(estado,offset,limite,ancora) {
  const q = estado._consultaLista || estado._tentativaLista;
  if (!q) return false;
  const ok = await consultarListagem(estado,q.url,q.campo,q.filtros,offset,limite ?? estado[q.chaves.limite],q.chaves);
  if (ok) posicionarListagem(ancora);
  return ok;
}
function repetirListagem(estado) {
  const q = estado._tentativaLista;
  if (q) return consultarListagem(estado,q.url,q.campo,q.filtros,q.offset,q.limite,q.chaves);
}
function listagemLocal(itens=[]) {
  return {
    dados:itens,limite:25,offset:0,carregandoLista:false,erroLista:'',
    get total(){ return this.dados.length; },
    get lista(){ return this.dados.slice(this.offset,this.offset+this.limite); },
    definir(valores){
      this.dados = valores || [];
      this.offset = Math.min(this.offset,Math.max(0,(Math.ceil(this.total/this.limite)-1)*this.limite));
    },
    ir(offset,limite=this.limite,ancora=null){
      this.limite = limiteListagem(limite);
      this.offset = Math.min(Math.max(0,Math.floor((Number(offset)||0)/this.limite)*this.limite),Math.max(0,(Math.ceil(this.total/this.limite)-1)*this.limite));
      posicionarListagem(ancora || this.$refs?.listagem);
    },
  };
}
