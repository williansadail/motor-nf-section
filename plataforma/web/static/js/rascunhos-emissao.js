// Persistência do preenchimento, sem XML, numeração, prévia ou envio automático.
const CAMPOS_RASCUNHO=['p','comEndereco','tomadorOnde','comIntermediario','interm','intermOnde','intermComEndereco','destOnde','destComEndereco','servicoId','comExt','exig','bmAtivo','bm','reemb','comObra','obraModo','obra','deducaoModo','docs','subst','ibscbs'];
function copiarRascunho(v){return JSON.parse(JSON.stringify(v));}
function chaveRascunho(){
  if(typeof crypto.randomUUID==='function') return crypto.randomUUID();
  const b=crypto.getRandomValues(new Uint8Array(16));
  b[6]=(b[6]&15)|64;b[8]=(b[8]&63)|128;
  const h=Array.from(b,n=>n.toString(16).padStart(2,'0')).join('');
  return h.slice(0,8)+'-'+h.slice(8,12)+'-'+h.slice(12,16)+'-'+h.slice(16,20)+'-'+h.slice(20);
}
function assinaturaRascunho(v){
  const ordenar=x=>Array.isArray(x) ? x.map(ordenar) : (x && typeof x==='object' ? Object.fromEntries(Object.keys(x).sort().map(k=>[k,ordenar(x[k])])) : x);
  return JSON.stringify(ordenar(v));
}
function restaurarCamposRascunho(padrao,valor){
  if(Array.isArray(padrao)){
    if(!Array.isArray(valor)) throw Error('Lista incompatível no rascunho.');
    return copiarRascunho(valor);
  }
  if(padrao && typeof padrao==='object'){
    if(!valor || typeof valor!=='object' || Array.isArray(valor)) throw Error('Grupo incompatível no rascunho.');
    const saida=copiarRascunho(padrao);
    for(const k of Object.keys(saida)) if(Object.hasOwn(valor,k)) saida[k]=restaurarCamposRascunho(saida[k],valor[k]);
    return saida;
  }
  if(typeof padrao!==typeof valor && !(typeof padrao==='string' && typeof valor==='number')) throw Error('Campo incompatível no rascunho.');
  return valor;
}
function rascunhosEmissao(){
  return {
    pgRascunhos:estadoListagem(), filtrosRascunhos:{q:'',empresa_id:'',estado:'rascunho'},
    rascunhoId:null, revisaoRascunho:null, tituloRascunho:'', salvoEm:null,
    salvandoRascunho:false, carregandoRascunho:false, erroRascunho:'', encaminhadoId:null,
    _baseRascunho:null, _ultimaEdicao:null, _chaveRascunho:null, _rascunhosProntos:false,
    _saindo:false, _confirmandoSaida:false, _edicaoVersao:0,
    formularioOcupado(){return this.ocupado || this.salvandoRascunho || this.carregandoRascunho;},
    dadosFormulario(){return Object.fromEntries(CAMPOS_RASCUNHO.map(k=>[k,copiarRascunho(this[k])]));},
    assinaturaFormulario(){return assinaturaRascunho({empresa_id:String(this.empresaId || ''),titulo:this.tituloRascunho,conteudo:this.dadosFormulario()});},
    formularioAlterado(){return this._baseRascunho!==null && this.assinaturaFormulario()!==this._baseRascunho;},
    estadoSalvamento(){
      if(this.encaminhadoId) return 'Encaminhado na solicitação #'+this.encaminhadoId;
      if(this.salvandoRascunho) return 'Salvando…';
      if(this.carregandoRascunho) return 'Carregando rascunho…';
      if(this.alterado) return 'Alterações não salvas';
      return this.salvoEm ? 'Salvo em '+fmtDataHora(this.salvoEm) : 'Novo preenchimento';
    },
    observarFormulario(){
      if(!this._rascunhosProntos) return;
      const assinatura=this.assinaturaFormulario();
      if(this._ultimaEdicao!==assinatura){
        this._ultimaEdicao=assinatura; this.xmlPrevia=''; this.previaId=''; this.previaPronta=false;
        this.previaPendencias=''; this.previaAvisos=[];
      }
    },
    async iniciarRascunhos(){
      this._baseRascunho=this.assinaturaFormulario(); this._rascunhosProntos=true;
      this._antesSair=e=>{if(!this._saindo && (this.alterado || this.ocupadoFormulario)){e.preventDefault();e.returnValue='';}};
      this._aoNavegar=async e=>{
        if(e.defaultPrevented || e.button!==0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
        const el=e.target.closest('a[href],button[data-sair]'); if(!el) return;
        const logout=el.hasAttribute('data-sair');
        if(!logout && (el.target==='_blank' || el.hasAttribute('download') || el.getAttribute('href').startsWith('#'))) return;
        if(!this.alterado && !this.ocupadoFormulario) return;
        e.preventDefault(); e.stopImmediatePropagation();
        if(this._confirmandoSaida || this.ocupadoFormulario) return;
        this._confirmandoSaida=true;
        try {if(await this.confirmarDescarte('Sair sem salvar?')){this._saindo=true; if(logout) await sair(); else location.assign(el.href);}}
        finally{this._confirmandoSaida=false;}
      };
      window.addEventListener('beforeunload',this._antesSair);
      document.addEventListener('click',this._aoNavegar,true);
      await this.buscarRascunhos();
    },
    destruirRascunhos(){
      ++this._edicaoVersao;
      window.removeEventListener('beforeunload',this._antesSair);
      document.removeEventListener('click',this._aoNavegar,true);
    },
    buscarRascunhos(nova=true){
      const f=nova ? Object.fromEntries(Object.entries(this.filtrosRascunhos).filter(([,v])=>String(v).trim())) : (this.pgRascunhos._consultaLista?.filtros || {estado:'rascunho'});
      return consultarListagem(this.pgRascunhos,'/api/rascunhos-emissao','itens',f,nova ? 0 : this.pgRascunhos.offset);
    },
    irRascunhos(offset,limite){return mudarPaginaListagem(this.pgRascunhos,offset,limite,this.$refs.rascunhos);},
    async confirmarDescarte(titulo='Substituir o preenchimento?'){
      if(!this.alterado) return true;
      return !!(await confirmar({titulo,texto:'Há alterações não salvas neste formulário. Para mantê-las, cancele e clique em Salvar rascunho antes de continuar. O último rascunho salvo será preservado.',rotuloOk:'Continuar sem salvar'}));
    },
    desvincularRascunho(){
      this.limparConferencia();
      ++this._edicaoVersao; this.rascunhoId=null; this.revisaoRascunho=null; this._chaveRascunho=null;
      this.tituloRascunho=''; this.salvoEm=null; this.erroRascunho=''; this.encaminhadoId=null;
    },
    async novoRascunho(){
      if(this.ocupadoFormulario || !(await this.confirmarDescarte('Iniciar um novo preenchimento?'))) return;
      this.desvincularRascunho(); this.limpar(); this._baseRascunho=this.assinaturaFormulario();
    },
    async pedirTrocaEmpresa(id,select){
      if(String(id)===String(this.empresaId)) return;
      if(this.ocupadoFormulario){select.value=String(this.empresaId);return;}
      if(!this.empresaId && !this.rascunhoId){
        const jaEditado=this.alterado;
        this.empresaId=id; await this.trocarEmpresa();
        if(!jaEditado) this._baseRascunho=this.assinaturaFormulario();
        return;
      }
      if(!(await this.confirmarDescarte('Trocar o emitente?'))){select.value=String(this.empresaId);return;}
      this.desvincularRascunho(); this.limpar(); this.empresaId=id;
      await this.trocarEmpresa(); this._baseRascunho=this.assinaturaFormulario();
    },
    async salvarRascunho(){
      if(this.ocupadoFormulario || !this.empresaId || this.encaminhadoId) return false;
      return this.persistirRascunho();
    },
    async salvarComoNovo(){
      if(this.ocupadoFormulario || !this.empresaId || this.encaminhadoId) return false;
      const titulo=(this.tituloRascunho.trim() || 'Rascunho').slice(0,92)+' (cópia)';
      this.desvincularRascunho(); this.tituloRascunho=titulo;
      return this.persistirRascunho();
    },
    async persistirRascunho(){
      this.salvandoRascunho=true; this.erroRascunho='';
      const versao=this._edicaoVersao;
      if(!this.tituloRascunho.trim()) this.tituloRascunho='Rascunho '+new Date().toLocaleString('pt-BR');
      this.tituloRascunho=this.tituloRascunho.trim();
      const dados={empresa_id:Number(this.empresaId),titulo:this.tituloRascunho.trim(),formato:1,conteudo:this.dadosFormulario()};
      const id=this.rascunhoId;
      try {
        if(!id && !this._chaveRascunho) this._chaveRascunho=chaveRascunho();
        const r=await api('/api/rascunhos-emissao'+(id ? '/'+id : ''),{method:id ? 'PUT' : 'POST',body:{...dados,...(id ? {revisao:this.revisaoRascunho} : {chave_cliente:this._chaveRascunho})}});
        if(versao!==this._edicaoVersao) return false;
        if(r.estado!=='rascunho') throw Error('Este rascunho já foi arquivado ou encaminhado. Abra um novo preenchimento.');
        this.rascunhoId=r.id; this.revisaoRascunho=r.revisao; this.salvoEm=r.atualizado_em;
        // A resposta pode ser de uma criação anterior cuja confirmação se perdeu.
        this._baseRascunho=assinaturaRascunho({empresa_id:String(r.empresa_id),titulo:r.titulo,conteudo:{...dados.conteudo,...r.conteudo}});
        await this.buscarRascunhos(false); return true;
      } catch(e){if(versao===this._edicaoVersao) this.erroRascunho='Não foi possível confirmar o salvamento. '+e.message;return false;}
      finally{this.salvandoRascunho=false;}
    },
    async retomarRascunho(item){
      if(this.ocupadoFormulario) return;
      this.carregandoRascunho=true; this.erroRascunho='';
      try {
        const r=await api('/api/rascunhos-emissao/'+item.id);
        if(r.formato!==1 || r.estado!=='rascunho') throw Error('Este rascunho não está disponível para edição. Atualize a lista.');
        const e=this.empresas.find(e=>e.id===r.empresa_id);
        if(!e) throw Error('Emitente indisponível no cadastro. O conteúdo salvo foi preservado.');
        if(!(await this.confirmarDescarte())) return;
        // Valida em memória antes de substituir qualquer campo do formulário.
        const estado=this.prepararFormularioRascunho(r.conteudo);
        if(estado.subst) this.motivosSubst=(await api('/api/eventos-emissao/motivos')).substituicao;
        const seq=await api('/api/emissao/sequencial/'+e.id);
        this.desvincularRascunho(); this.empresaId=String(e.id); this.empresa=e; this.seq=seq;
        for(const k of CAMPOS_RASCUNHO) this[k]=estado[k];
        this.rascunhoId=r.id; this.revisaoRascunho=r.revisao; this.tituloRascunho=r.titulo; this.salvoEm=r.atualizado_em;
        this.busca={ocupado:false,origem:''}; this.nbsBusca=''; this.nbsDescricao=''; this.nbsSugestoes=[];
        this.xmlPrevia=''; this.previaId=''; this.previaPronta=false;
        this._baseRascunho=this.assinaturaFormulario();
        this.$refs.formulario?.scrollIntoView({block:'start'});
        this.$nextTick(()=>this.$refs.tituloRascunho?.focus({preventScroll:true}));
      } catch(e){this.erroRascunho='Não foi possível retomar. '+e.message;}
      finally{this.carregandoRascunho=false;}
    },
    async mudarEstadoRascunho(r,acao){
      if(this.ocupadoFormulario) return;
      if(acao==='arquivar' && !(await confirmar({titulo:'Arquivar rascunho?',texto:'O preenchimento salvo será mantido em Arquivados e poderá ser restaurado.'+(this.rascunhoId===r.id && this.alterado ? ' As alterações ainda não salvas no formulário serão descartadas.' : ''),rotuloOk:'Arquivar'}))) return;
      if(this.ocupadoFormulario) return;
      this.carregandoRascunho=true; this.erroRascunho='';
      try {
        await api('/api/rascunhos-emissao/'+r.id+'/'+acao,{method:'POST',body:{revisao:r.revisao}});
        if(this.rascunhoId===r.id){this.desvincularRascunho();this.limpar();this._baseRascunho=this.assinaturaFormulario();}
        await this.buscarRascunhos(false);
        toast(acao==='arquivar' ? 'Rascunho arquivado. Disponível no filtro Arquivados.' : 'Rascunho restaurado. Disponível no filtro Em edição.');
      } catch(e){this.erroRascunho=e.message;}
      finally{this.carregandoRascunho=false;}
    },
  };
}
