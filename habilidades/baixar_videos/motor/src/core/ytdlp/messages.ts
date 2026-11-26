import {classifyYtDlpStderr, extractLastError, type YtDlpErrorKind} from 'ytdlp-errors'
import {AppError} from '@shared/errors'

// Mensagens em PT-BR para cada categoria de erro do yt-dlp (classificação do pacote MIT ytdlp-errors).
export const KIND_MESSAGES: Record<YtDlpErrorKind, string> = {
	botBlock: 'O site pediu verificação anti-robô e bloqueou o acesso. Tente novamente mais tarde. (Cookies estão desativados nesta versão.)',
	ipBlock: 'O site bloqueou o seu endereço de IP (ou o de uma VPN/rede compartilhada). Tente outra rede.',
	rateLimit: 'O site limitou as requisições (muitas tentativas seguidas). Aguarde alguns minutos e tente de novo.',
	ageRestricted: 'Este vídeo tem restrição de idade e exige login. Esta versão não usa cookies, então não é possível baixá-lo.',
	unavailable: 'Vídeo indisponível: foi removido, está privado ou não existe mais.',
	formatUnavailable: 'A qualidade escolhida não está disponível para este vídeo. Escolha outra qualidade.',
	geoBlocked: 'Este vídeo não está disponível na sua região.',
	drmProtected: 'Este vídeo tem proteção DRM e não pode ser baixado.',
	loginRequired: 'Este vídeo exige login. Esta versão não usa cookies, então não é possível baixá-lo.',
	outOfDiskSpace: 'Sem espaço em disco na pasta de destino. Libere espaço ou escolha outra pasta.',
	outputNotWritable: 'Não foi possível gravar na pasta de destino. Escolha outra pasta.',
	chunkTransferFailure: 'A conexão caiu durante o download. Tente novamente (o progresso parcial é reaproveitado).',
	missingDependency: 'Falta um componente (FFmpeg ou yt-dlp). Use "Instalar componentes" e tente novamente.',
	postprocessFailure: 'O vídeo foi baixado, mas falhou ao juntar/converter com o FFmpeg.',
	parse: 'Não consegui interpretar a resposta do site. O yt-dlp pode estar desatualizado para este endereço.',
	network: 'Falha de rede. Verifique sua conexão e tente novamente.',
	unsupportedUrl: 'Este endereço não é suportado pelo yt-dlp.',
	noSubtitles: 'Sem legendas para este vídeo.',
	unknown: 'Não foi possível concluir (motivo não identificado). Se o site usa um player incorporado de terceiros, o yt-dlp pode simplesmente não suportá-lo.'
}

/** Converte o stderr do yt-dlp em um AppError em português. Detalhe técnico só no `detail`. */
export function errorFromStderr(stderr: string, fallbackCode = 'ytdlp_failed'): AppError {
	const {kind} = classifyYtDlpStderr(stderr)
	const base = KIND_MESSAGES[kind]
	if (kind !== 'unknown') return new AppError(`ytdlp_${kind}`, base)
	const last = extractLastError(stderr)
	const detail = last ? ` Detalhe técnico: ${last.slice(0, 160)}` : ''
	return new AppError(fallbackCode, `${base}${detail}`)
}
