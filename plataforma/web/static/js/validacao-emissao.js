// Orientação do preenchimento. As regras fiscais continuam no servidor.
function caminhoCampoEmissao(modelo){
  const aliases={empresaId:'empresa_id',servicoId:'servico.codigo_tributacao_nacional',nbsBusca:'servico.nbs',
    comEndereco:'tomador.endereco',tomadorOnde:'tomador',comIntermediario:'intermediario',intermOnde:'intermediario',
    intermComEndereco:'intermediario.endereco',destOnde:'ibscbs.destinatario',destComEndereco:'ibscbs.destinatario.endereco',
    comObra:'servico.obra',obraModo:'servico.obra',deducaoModo:'valores.deducao_documentos',
    bmAtivo:'tributacao_municipal.beneficio_municipal','bm.modo':'tributacao_municipal.beneficio_municipal',
    'bm.numero':'tributacao_municipal.beneficio_municipal.numero','bm.valor':'tributacao_municipal.beneficio_municipal.reducao_valor',
    'bm.percentual':'tributacao_municipal.beneficio_municipal.reducao_percentual','exig.ativa':'tributacao_municipal.exigibilidade_suspensa'};
  return aliases[modelo] || modelo.replace(/^p\./,'').replace(/^interm\./,'intermediario.')
    .replace(/^subst\./,'substituicao.').replace(/^obra\./,'servico.obra.')
    .replace(/^comExt\./,'servico.comercio_exterior.').replace(/^exig\./,'tributacao_municipal.exigibilidade_suspensa.');
}
function campoDocumentoEmissao(base,i,campo){
  const fornecedor={documento:'documento',nome:'nome',logradouro:'endereco.logradouro',numero:'endereco.numero',
    bairro:'endereco.bairro',codigo_municipio:'endereco.codigo_municipio',cep:'endereco.cep'};
  const c=campo.startsWith('fornecedor_') ? 'fornecedor.'+fornecedor[campo.slice(11)] : campo;
  return base+'.'+i+'.'+c;
}
function grupoCampoEmissao(campo){
  if(campo==='empresa_id') return 'prestador';
  if(/^(tomador|intermediario|ibscbs\.destinatario)(\.|$)/.test(campo)) return 'tomador';
  if(campo==='competencia' || campo.startsWith('servico.')) return 'servico';
  if(campo.startsWith('valores')) return 'valores';
  if(campo.startsWith('tributacao_municipal')) return 'municipal';
  if(campo.startsWith('tributacao_federal')) return 'federal';
  if(campo.startsWith('total_tributos') || campo==='referencia_externa') return 'totais';
  if(campo.startsWith('ibscbs')) return 'ibscbs';
  if(campo.startsWith('substituicao')) return 'substituicao';
  return '';
}
const NOMES_GRUPOS_EMISSAO={prestador:'Prestador',tomador:'Tomador, destinatário e intermediário',servico:'Serviço',
  valores:'Valores e deduções',municipal:'Tributação municipal',federal:'Tributação federal',
  totais:'Total dos tributos',ibscbs:'IBS/CBS',substituicao:'Substituição',geral:'Informações gerais'};

function validacaoEmissao(){
  return {
    errosPreenchimento:[],avisosPreenchimento:[],conferenciaTentada:false,conferindoPreenchimento:false,
    conferenciaDesatualizada:false,erroConferencia:'',_assinaturaConferida:null,_conferenciaVersao:0,_timerConferencia:null,
    assinaturaPreenchimento(){return assinaturaRascunho({empresa_id:String(this.empresaId || ''),conteudo:this.dadosFormulario()});},
    acompanharPreenchimento(){
      if(this.conferenciaTentada && this._assinaturaConferida!==this.assinaturaPreenchimento()) this.conferenciaDesatualizada=true;
    },
    limparConferencia(){
      ++this._conferenciaVersao; clearTimeout(this._timerConferencia);
      this.errosPreenchimento=[];this.avisosPreenchimento=[];this.conferenciaTentada=false;
      this.conferindoPreenchimento=false;this.conferenciaDesatualizada=false;this.erroConferencia='';this._assinaturaConferida=null;
    },
    camposConferencia(){return Array.from(this.$refs.formulario?.querySelectorAll?.('[data-campo-emissao]') || []);},
    elementoPendencia(campo){
      const campos=this.camposConferencia();
      return campos.find(e=>e.dataset.campoEmissao===campo && !e.disabled && e.type!=='hidden')
        || campos.find(e=>e.dataset.campoEmissao.startsWith(campo+'.') && !e.disabled);
    },
    rotuloPendencia(erro){
      const el=erro.campo && this.elementoPendencia(erro.campo);
      const doc=erro.campo.match(/^(valores\.deducao_documentos|ibscbs\.reembolsos)\.(\d+)/);
      const prefixo=doc ? (doc[1]==='valores.deducao_documentos' ? 'Documento de dedução ' : 'Documento de reembolso ')+(Number(doc[2])+1)+' — ' : '';
      return prefixo+(el?.dataset.rotuloEmissao || NOMES_GRUPOS_EMISSAO[grupoCampoEmissao(erro.campo)] || 'Conferência da emissão');
    },
    focarPendencia(erro){
      const elInicial=erro.campo && this.elementoPendencia(erro.campo);
      const grupo=elInicial?.closest('[data-grupo-emissao]')?.dataset.grupoEmissao || grupoCampoEmissao(erro.campo);
      if(grupo) this.lembrarGrupo(grupo,true);
      this.$nextTick(()=>{
        const el=erro.campo && this.elementoPendencia(erro.campo);
        const destino=el || this.$refs.formulario?.querySelector?.('[data-grupo-emissao="'+grupo+'"] summary') || this.$refs.conferencia;
        destino?.scrollIntoView({block:'center',behavior:'smooth'});destino?.focus({preventScroll:true});
      });
    },
    mostrarConferencia(){this.$nextTick(()=>{this.$refs.conferencia?.scrollIntoView({block:'start',behavior:'smooth'});this.$refs.conferencia?.focus({preventScroll:true});});},
    pendenciasInterface(){
      const erros=[];
      if(!this.empresaId) erros.push({campo:'empresa_id',mensagem:'Escolha o emitente no passo Prestador.'});
      const pessoa=(p,onde,obrigatoria,campo,endereco)=>{
        const preenchida=obrigatoria || [p.nome,p.documento,p.nif,p.email,p.telefone,p.inscricao_municipal].some(v=>String(v || '').trim()) || endereco;
        if(!preenchida) return;
        const id=onde==='br' ? 'documento' : (onde==='ext' ? 'nif' : 'motivo_sem_nif');
        if(!String(p[id] || '').trim()) erros.push({campo:campo+'.'+id,mensagem:onde==='br' ? 'Informe o CPF ou CNPJ para identificar a pessoa.' : 'Informe a identificação fiscal da pessoa.'});
      };
      pessoa(this.p.tomador,this.tomadorOnde,false,'tomador',this.comEndereco);
      if(this.comIntermediario) pessoa(this.interm,this.intermOnde,true,'intermediario',this.intermComEndereco);
      if(this.ibscbs?.ind_dest==='1') pessoa(this.ibscbs.destinatario,this.destOnde,true,'ibscbs.destinatario',this.destComEndereco);
      if(this.bmAtivo==='sim' && !String(this.bm.numero).trim()) erros.push({campo:'tributacao_municipal.beneficio_municipal.numero',mensagem:'Informe o identificador do benefício municipal ou desative esse bloco.'});
      if(this.deducaoModo==='documentos' && !this.docs.length) erros.push({campo:'valores.deducao_documentos',mensagem:'Adicione um documento ou altere a forma de dedução.'});
      if(this.ibscbs?.compraGov && !this.ibscbs.tipo_ente_governamental) erros.push({campo:'ibscbs.tipo_ente_governamental',mensagem:'Escolha o ente governamental.'});
      // Tipos nativos (e-mail/data) e campos condicionais já marcados na tela.
      for(const el of this.camposConferencia()){
        if(el.disabled || !el.willValidate || el.validity.valid || el.closest('[x-show]')?.style.display==='none') continue;
        const campo=el.dataset.campoEmissao;
        const mensagem=el.validity.valueMissing ? 'Preencha este campo.' : el.validity.typeMismatch ? (el.type==='email' ? 'Informe um e-mail válido, como nome@empresa.com.br.' : 'Confira o formato deste campo.') : el.validity.rangeOverflow && el.type==='date' ? 'A competência não pode ser posterior a hoje.' : 'Confira o valor informado neste campo.';
        if(!erros.some(e=>e.campo===campo)) erros.push({campo,mensagem});
      }
      return erros;
    },
    async verificarPreenchimento(focar=true){
      if(this.ocupadoFormulario || this.encaminhadoId) return false;
      clearTimeout(this._timerConferencia);
      const versao=++this._conferenciaVersao, assinatura=this.assinaturaPreenchimento();
      this.conferenciaTentada=true;this.conferindoPreenchimento=true;this.erroConferencia='';
      const locais=this.pendenciasInterface();
      try{
        const r=this.empresaId ? await api('/api/emissao/'+this.empresaId+'/validar',{method:'POST',body:this.corpo()}) : {erros:[],avisos:[]};
        if(versao!==this._conferenciaVersao) return false;
        if(assinatura!==this.assinaturaPreenchimento()){this.conferenciaDesatualizada=true;return false;}
        const erros=[...locais];
        for(const e of r.erros){
          const jaOrientado=erros.some(x=>e.campo ? x.campo===e.campo || x.campo.startsWith(e.campo+'.') : !x.campo && x.mensagem===e.mensagem);
          if(!jaOrientado) erros.push(e);
        }
        this.errosPreenchimento=erros;this.avisosPreenchimento=r.avisos || [];
        this._assinaturaConferida=assinatura;this.conferenciaDesatualizada=false;
        if(focar) this.mostrarConferencia();
        return !erros.length;
      } catch(e){
        if(versao===this._conferenciaVersao && assinatura===this.assinaturaPreenchimento()){
          this.errosPreenchimento=locais;this.erroConferencia='Não foi possível concluir a conferência. '+e.message;
          this.conferenciaDesatualizada=true;if(focar) this.mostrarConferencia();
        }
        return false;
      } finally {if(versao===this._conferenciaVersao) this.conferindoPreenchimento=false;}
    },
    agendarConferencia(evento){
      if(!this.conferenciaTentada || !this.conferenciaDesatualizada || !evento.target.matches('[data-campo-emissao]')) return;
      clearTimeout(this._timerConferencia);this._timerConferencia=setTimeout(()=>this.verificarPreenchimento(false),250);
    },
    conferirAntesDaAcao(){
      const erros=this.pendenciasInterface();
      if(!erros.length) return true;
      this.conferenciaTentada=true;this.errosPreenchimento=erros;this.conferenciaDesatualizada=true;
      this.erroConferencia='';this.mostrarConferencia();return false;
    },
    erroAcaoEmissao(erro){
      if(erro.status!==422){toast(erro.message,'err');return;}
      const detalhes=erro.detalhes;
      this.errosPreenchimento=Array.isArray(detalhes) ? detalhes.map(d=>({
        campo:(d.loc || []).filter((v,i)=>!(i===0 && v==='body')).filter((v,i)=>!(i===0 && v==='pedido')).join('.'),
        mensagem:d.type==='missing' ? 'Preencha este campo.' : d.type==='value_error' ? d.msg.replace(/^Value error, /,'') : 'Confira o formato e o valor deste campo.'
      })) : detalhes?.erros?.length ? detalhes.erros.map(mensagem=>({campo:'',mensagem})) : [{campo:'',mensagem:typeof detalhes==='string' ? detalhes : (detalhes?.mensagem || erro.message)}];
      this.conferenciaTentada=true;this.conferenciaDesatualizada=false;this._assinaturaConferida=this.assinaturaPreenchimento();
      this.erroConferencia='';this.mostrarConferencia();
    },
  };
}

document.addEventListener('alpine:init',()=>{
  let sequencia=0;
  Alpine.directive('campo-emissao',(el,{expression},{evaluate,effect,cleanup})=>{
    const modelo=el.getAttribute('x-model') || el.getAttribute('x-moeda') || el.getAttribute('x-municipio') || '';
    const rotulo=el.closest('label');
    const texto=rotulo?.cloneNode(true);
    texto?.querySelectorAll('input,select,textarea,.ajuda,.sugestoes').forEach(n=>n.remove());
    el.dataset.rotuloEmissao=texto?.textContent.replace(/\s+/g,' ').trim() || 'Campo';
    if(!el.hasAttribute('aria-label')) el.setAttribute('aria-label',el.dataset.rotuloEmissao);
    const mensagem=document.createElement('span');mensagem.className='erro-campo';mensagem.id='erro-emissao-'+(++sequencia);mensagem.hidden=true;
    rotulo?.append(mensagem);
    let marcador=null;
    if(el.required && rotulo && !rotulo.querySelector('.req')){
      marcador=document.createElement('span');marcador.className='obrigatorio-emissao';marcador.textContent=' *';marcador.setAttribute('aria-hidden','true');
      rotulo.insertBefore(marcador,el);
    }
    const anterior=el.getAttribute('aria-describedby') || '';
    effect(()=>{
      const campo=expression ? evaluate(expression) : caminhoCampoEmissao(modelo);
      el.dataset.campoEmissao=campo;
      const erros=evaluate('errosPreenchimento');
      const erro=erros.find(e=>e.campo===campo);
      mensagem.textContent=erro?.mensagem || '';mensagem.hidden=!erro;
      el.setAttribute('aria-invalid',erro ? 'true' : 'false');
      el.setAttribute('aria-describedby',[anterior,erro ? mensagem.id : ''].filter(Boolean).join(' '));
      if(el.required) el.setAttribute('aria-required','true');
    });
    cleanup(()=>{mensagem.remove();marcador?.remove();});
  });
});
