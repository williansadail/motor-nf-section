// Consulta de notas: filtros em edição e filtros dos resultados são separados.
// Assim a exportação sempre corresponde à lista exibida, mesmo antes de Buscar.
function notas() {
  const vazio = () => ({empresa_id:'', ator:'', situacao:'', emissao_de:'', emissao_ate:'', competencia_de:'', competencia_ate:'', valor_min:'', valor_max:'', numero:'', chave:'', tomador_doc:'', municipio:'', texto:''});
  const parametros = (filtros, restrita, extra = {}) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries({...filtros, ...extra})) {
      if (v !== '' && v !== null && v !== undefined) p.set(k, v);
    }
    if (restrita) p.set('ambiente', 'todos');
    return p.toString();
  };
  const dataLocal = d => [d.getFullYear(), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-');
  let origemDetalhe = null, scrollLista = 0;
  return {
    empresas: [], f: vazio(), incluirRestrita: false, periodo: '', lista: [], total: null, limite: 25, offset: 0,
    aplicados: vazio(), restritaAplicada: false, carregando: false, erroBusca: '', _buscaVersao: 0,
    ultimaBuscaOffset: 0, ultimaBuscaAplicar: true, ultimaBuscaLimite: 25,
    detalhe: null, notaAberta: null, carregandoDetalhe: false, erroDetalhe: '', _detalheVersao: 0,
    pedidoEvento: null, cancelando: false, _timerEvt: null,
    async iniciar() {
      try { this.empresas = await api('/api/empresas'); }
      catch (e) { this.erroBusca = 'Não foi possível carregar as empresas: '+e.message; }
      const p = new URLSearchParams(location.search);
      if (p.get('chave')) { this.f.chave = p.get('chave'); this.incluirRestrita = true; }
      await this.buscar(0);
    },
    quantidadeAvancados() {
      return Object.entries(this.f).filter(([k,v]) => !['empresa_id','situacao','texto'].includes(k) && v !== '' && v !== null).length + Number(this.incluirRestrita);
    },
    alterarPeriodo() {
      if (this.periodo === 'personalizado') {
        this.$refs.filtrosAvancados.open = true;
        this.$nextTick(() => this.$refs.filtrosAvancados.querySelector('input[type=date]').focus());
        return;
      }
      const hoje = new Date(), ano = hoje.getFullYear(), mes = hoje.getMonth();
      let inicio = null, fim = null;
      if (this.periodo === 'mes') { inicio = new Date(ano,mes,1); fim = new Date(ano,mes+1,0); }
      if (this.periodo === 'anterior') { inicio = new Date(ano,mes-1,1); fim = new Date(ano,mes,0); }
      if (this.periodo === '30dias') { inicio = new Date(ano,mes,hoje.getDate()-29); fim = hoje; }
      this.f.emissao_de = inicio ? dataLocal(inicio) : '';
      this.f.emissao_ate = fim ? dataLocal(fim) : '';
    },
    filtrosAlterados() {
      return this.total !== null && parametros(this.f,this.incluirRestrita) !== parametros(this.aplicados,this.restritaAplicada);
    },
    filtrosAplicados() {
      const nomes = {empresa_id:'Empresa', ator:'Papel', situacao:'Situação', emissao_de:'Emissão desde', emissao_ate:'Emissão até', competencia_de:'Competência desde', competencia_ate:'Competência até', valor_min:'Valor mínimo', valor_max:'Valor máximo', numero:'Número', chave:'Chave', tomador_doc:'CPF/CNPJ do tomador', municipio:'Município', texto:'Descrição'};
      const itens = Object.entries(this.aplicados).filter(([,v]) => v !== '' && v !== null).map(([chave, valor]) => {
        if (chave === 'empresa_id') valor = this.empresas.find(e => String(e.id) === String(valor))?.razao_social || valor;
        if (chave.endsWith('_de') || chave.endsWith('_ate')) valor = fmtData(valor);
        if (chave.startsWith('valor_')) valor = fmtMoeda(valor);
        if (valor === 'substituida') valor = 'substituída';
        return {chave, rotulo:nomes[chave]+': '+valor};
      });
      itens.push({chave:'ambiente', rotulo:this.restritaAplicada ? 'Produção e homologação' : 'Produção'});
      return itens;
    },
    url(base) { return base+'?'+parametros(this.aplicados,this.restritaAplicada); },
    async ir(offset,limite=this.limite) {
      if (await this.buscar(offset,false,limite)) posicionarListagem(this.$refs.listagem);
    },
    async buscar(offset, aplicar = true, limite=this.limite) {
      const filtros = {...(aplicar ? this.f : this.aplicados)}, restrita = aplicar ? this.incluirRestrita : this.restritaAplicada;
      this.ultimaBuscaOffset = Math.max(0,offset || 0); this.ultimaBuscaAplicar = aplicar;
      this.ultimaBuscaLimite = limite;
      for (const [inicio,fim,nome] of [['emissao_de','emissao_ate','emissão'],['competencia_de','competencia_ate','competência']]) {
        if (filtros[inicio] && filtros[fim] && filtros[inicio] > filtros[fim]) {
          this.erroBusca = 'Confira o período de '+nome+': a data inicial deve ser anterior ou igual à final.';
          this.$refs.filtrosAvancados.open = true;
          return;
        }
      }
      const versao = ++this._buscaVersao, tamanho = [10,25,50,100].includes(Number(limite)) ? Number(limite) : 25;
      let proximoOffset = Math.max(0,Math.floor((Number(offset)||0)/tamanho)*tamanho);
      this.carregando = true; this.erroBusca = '';
      try {
        let r = await api('/api/nfse?'+parametros(filtros,restrita,{limite:tamanho,offset:proximoOffset}));
        if (versao !== this._buscaVersao) return;
        if (r.total > 0 && proximoOffset >= r.total) {
          proximoOffset = Math.floor((r.total-1)/tamanho)*tamanho;
          r = await api('/api/nfse?'+parametros(filtros,restrita,{limite:tamanho,offset:proximoOffset}));
          if (versao !== this._buscaVersao) return;
        }
        this.lista = r.notas; this.total = r.total; this.offset = r.total ? proximoOffset : 0; this.limite = tamanho;
        this.aplicados = filtros; this.restritaAplicada = restrita;
        return true;
      } catch (e) {
        if (versao === this._buscaVersao) this.erroBusca = 'Não foi possível buscar as notas. '+(this.total !== null ? 'Os resultados anteriores foram mantidos. ' : '')+e.message;
      } finally { if (versao === this._buscaVersao) this.carregando = false; }
    },
    limpar() { this.f = vazio(); this.incluirRestrita = false; this.periodo = ''; return this.buscar(0); },
    campoDetalhe(campo) {
      return Object.values(this.detalhe?.grupos || {}).flat().find(i => i.campo === campo)?.valor || '';
    },
    async abrir(id) {
      const versao = ++this._detalheVersao;
      this.notaAberta = id; this.detalhe = null; this.pedidoEvento = null;
      this.erroDetalhe = ''; this.carregandoDetalhe = true;
      const painel = this.$refs.painelNota;
      if (!painel.open) {
        origemDetalhe = document.activeElement; scrollLista = window.scrollY;
        painel.showModal(); document.documentElement.classList.add('nota-aberta');
      }
      painel.querySelector('.detalhe-nota-corpo').scrollTop = 0;
      try {
        const detalhe = await api('/api/nfse/'+id);
        if (versao !== this._detalheVersao) return;
        this.detalhe = detalhe;
        this.carregandoDetalhe = false;
        try {
          const ps = await api('/api/eventos-emissao?chave='+detalhe.chave_acesso);
          if (versao === this._detalheVersao) this.pedidoEvento = ps[0] || null;
        } catch (e) { /* A consulta da nota independe do histórico de pedidos. */ }
      } catch (e) { if (versao === this._detalheVersao) this.erroDetalhe = 'Não foi possível abrir esta nota. '+e.message; }
      finally { if (versao === this._detalheVersao) this.carregandoDetalhe = false; }
    },
    fecharSeFora(evento) {
      if (evento.target !== this.$refs.painelNota) return;
      const r = this.$refs.painelNota.getBoundingClientRect();
      if (evento.clientX < r.left || evento.clientX > r.right || evento.clientY < r.top || evento.clientY > r.bottom) this.fecharDetalhe();
    },
    fecharDetalhe() {
      ++this._detalheVersao; clearInterval(this._timerEvt);
      this.$refs.painelNota.close(); document.documentElement.classList.remove('nota-aberta');
      this.detalhe = null; this.erroDetalhe = ''; this.carregandoDetalhe = false;
      this.$nextTick(() => {
        window.scrollTo({top:scrollLista,behavior:'instant'});
        if (origemDetalhe?.isConnected) origemDetalhe.focus({preventScroll:true});
      });
    },
    async cancelar() {
      const d = this.detalhe;
      try {
        const motivos = await api('/api/eventos-emissao/motivos');
        const opcoes = motivos.cancelamento.map(m => m.codigo+' '+m.descricao).join(' · ');
        if (!(await confirmar({titulo:'Cancelar a NFS-e nº '+d.numero+'?', texto:'O cancelamento é registrado no SEFIN e não volta atrás. Para corrigir uma nota e continuar com a operação, o caminho é a substituição.', perigoso:true, rotuloOk:'Continuar'}))) return;
        const codigo = await pedirCampo({titulo:'Motivo do cancelamento', texto:'Códigos: '+opcoes, campo:{rotulo:'Código',tipo:'text'}, rotuloOk:'Continuar'});
        if (!codigo) return;
        const texto = await pedirCampo({titulo:'Justificativa', texto:'De '+motivos.justificativa.minimo+' a '+motivos.justificativa.maximo+' caracteres. Fica registrada na nota.', campo:{rotulo:'Justificativa',tipo:'text',minlength:motivos.justificativa.minimo},rotuloOk:'Pedir cancelamento'});
        if (!texto) return;
        this.cancelando = true;
        this.pedidoEvento = await api('/api/eventos-emissao/nfse/'+d.id+'/cancelar',{method:'POST',body:{motivo_codigo:codigo.trim(),motivo_texto:texto}});
        toast('Cancelamento na fila · pedido #'+this.pedidoEvento.id);
        this.acompanhar(d.id);
      } catch (e) { toast(e.message,'err'); }
      finally { this.cancelando = false; }
    },
    acompanhar(nfseId) {
      clearInterval(this._timerEvt);
      let tentativas = 0;
      this._timerEvt = setInterval(async () => {
        if (!this.pedidoEvento || ++tentativas > 20) { clearInterval(this._timerEvt); return; }
        try {
          const versao = this._detalheVersao;
          const p = await api('/api/eventos-emissao/'+this.pedidoEvento.id);
          if (versao !== this._detalheVersao || !this.$refs.painelNota.open) return;
          this.pedidoEvento = p;
          if (!p.ativo) {
            clearInterval(this._timerEvt);
            toast('Pedido #'+p.id+' → '+p.status,p.status === 'registrado' ? 'ok' : 'err');
            await this.abrir(nfseId); await this.buscar(this.offset,false);
          }
        } catch (e) { clearInterval(this._timerEvt); }
      },3000);
    },
    destroy() {
      ++this._buscaVersao; ++this._detalheVersao;
      clearInterval(this._timerEvt); document.documentElement.classList.remove('nota-aberta');
    },
  };
}
