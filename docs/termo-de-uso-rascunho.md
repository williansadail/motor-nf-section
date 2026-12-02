# Termo de uso — rascunho

**Isto não é parecer jurídico.** É um rascunho de pontos a cobrir, para revisar com um advogado
antes de usar com qualquer parceiro pagante. Não é pré-requisito para o parceiro de teste
não-comercial (ver `docs/distribuicao-parceiros.md`).

## Pontos a cobrir

1. **Titularidade do software.** O sistema (código, marca "Section Digital"/"SectionEmissor") é
   de propriedade da Section Digital. O parceiro recebe uma licença de uso da instância
   fornecida a ele, não o código-fonte nem direito de sublicenciar ou revender.

2. **Os dados são do parceiro.** Notas fiscais, certificados, cadastros de clientes e tudo o que
   o escritório contábil insere na própria instância pertencem a ele. A Section Digital acessa a
   instância só para operar/dar suporte, nunca para usar os dados fiscais para outro fim.

3. **Isolamento entre parceiros.** Cada parceiro roda numa VPS própria — banco de dados, cofre de
   certificados e domínio isolados. Não há acesso cruzado entre instâncias de parceiros
   diferentes.

4. **O que está incluído.**
   - Hospedagem da instância (a VPS é provisionada e paga por [a definir: você ou o parceiro]).
   - Atualizações de versão, aplicadas remotamente pela Section Digital.
   - Backup diário local; definir se o envio para fora da VPS (offsite) está incluído ou é
     contratado à parte (ver item pendente em `docs/arquitetura-checklist.md`, seção 3).
   - Suporte: canal e prazo de resposta (a definir).

5. **O que não está incluído.** Customização por parceiro (white-label, fluxos exclusivos),
   integração com sistemas terceiros do escritório, responsabilidade por indisponibilidade do
   gov.br (SEFIN/ADN) ou de serviços de terceiros usados pela plataforma.

6. **Exportação de dados no encerramento.** Se o parceiro encerrar o contrato, ele tem direito a
   exportar os próprios dados: XML das notas emitidas (em ZIP) e um `pg_dump` do banco da
   instância dele — o sistema já produz os dois. Definir prazo (ex.: 30 dias após o encerramento)
   antes de apagar a VPS.

7. **Responsabilidade fiscal.** O parceiro (escritório contábil) segue responsável pela exatidão
   dos dados inseridos e pelas obrigações fiscais dos próprios clientes; a plataforma é uma
   ferramenta de emissão, não presta serviço contábil.

8. **Disponibilidade e limites.** Definir se há SLA formal ou "melhor esforço"; e o que acontece
   em caso de uso muito acima do combinado (ex.: volume de notas) — hoje o sistema aguenta bem
   até a faixa descrita em `docs/arquitetura-checklist.md`, seção 9.

9. **Reajuste e cancelamento.** Condições comerciais (fora do escopo técnico deste rascunho) —
   preço, periodicidade, aviso prévio para cancelamento de qualquer lado.
