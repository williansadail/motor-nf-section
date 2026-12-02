# Trabalho neste repositório

- O usuário solicitou controle de versão contínuo: ao concluir uma alteração autorizada, verificar os testes apropriados e registrar um commit descritivo no Git.
- Preservar alterações existentes; nunca usar reset/clean para preparar uma entrega.
- Nunca versionar .env, certificados, chaves, dados fiscais, backups ou preferências locais de ferramentas.
- Versionar releases em pyproject.toml e CHANGELOG.md e criar tags anotadas vX.Y.Z após validar a entrega.
- Identificar a imagem implantada pelo commit Git. Antes de migrar produção, criar backup verificável e preparar a reversão de código preservando os dados.
- Se houver remoto configurado e o usuário tiver autorizado o envio, enviar os commits e as tags da entrega. Sem remoto, manter o histórico local e informar que o envio depende da URL.
- Usar testes sintéticos. Não consultar serviços fiscais nem transmitir documentos reais apenas para testar a implementação.
