/**
 * Interface wording in English, French, Kiswahili and Brazilian Portuguese.
 * The language is fixed at build time (LANG=en|fr|sw|pt, see vite.config.ts), so each published
 * page is one language with no English left inside a translated copy. Dataset text (notes,
 * titles, footage lines) is translated at build time from matches/<match>.i18n.json.
 * Keys are the English wording; {name} marks a value filled in at run time.
 */
declare const __LANG__: 'en' | 'fr' | 'sw' | 'pt';
export const LANG = __LANG__;
export const HTML_LANG = { en: 'en', fr: 'fr', sw: 'sw', pt: 'pt-BR' }[LANG];
export const NUMBER_LOCALE = { en: 'en-GB', fr: 'fr-FR', sw: 'sw-KE', pt: 'pt-BR' }[LANG];

type Row = [fr: string, sw: string, pt: string];
const D: Record<string, Row> = {
  // Header and first screen
  'MatchIQ 3D pitch analysis': ['Analyse MatchIQ sur terrain 3D', 'Uchambuzi wa MatchIQ kwenye uwanja wa 3D', 'Análise MatchIQ em campo 3D'],
  'For coaches and analysts: press Play to replay each passage on a 3D pitch, with the coaching notes read aloud.': [
    'Pour les entraîneurs et les analystes : appuyez sur Lecture pour revoir chaque séquence sur un terrain 3D, avec les notes de coaching lues à voix haute.',
    'Kwa makocha na wachambuzi: bonyeza Cheza ili kurudia kila tukio kwenye uwanja wa 3D, huku maelezo ya ukocha yakisomwa kwa sauti.',
    'Para treinadores e analistas: aperte Reproduzir para rever cada lance num campo 3D, com as notas de treino lidas em voz alta.'],
  'Match page': ['Page du match', 'Ukurasa wa mechi', 'Página da partida'],
  'Talk to us': ['Parlez-nous', 'Zungumza nasi', 'Fale conosco'],
  'Camera view': ['Vue caméra', 'Mwonekano wa kamera', 'Visão da câmera'],
  'Broadcast': ['Télé', 'Televisheni', 'Transmissão'],
  'Tactical': ['Tactique', 'Kimbinu', 'Tática'],
  'Behind goal': ['Derrière le but', 'Nyuma ya goli', 'Atrás do gol'],
  '3D pitch. Drag to orbit, pinch or scroll to zoom, click a player or ball path to inspect it.': [
    'Terrain 3D. Faites glisser pour tourner, pincez ou faites défiler pour zoomer, cliquez sur un joueur ou une trajectoire pour l’examiner.',
    'Uwanja wa 3D. Buruta ili kuzungusha, bana au sogeza ili kukuza, bofya mchezaji au njia ya mpira ili kuikagua.',
    'Campo 3D. Arraste para girar, use pinça ou rolagem para dar zoom, clique num jogador ou trajetória da bola para inspecionar.'],
  'Layers': ['Calques', 'Tabaka', 'Camadas'],
  'Threat surface': ['Surface de menace', 'Ramani ya tishio', 'Superfície de ameaça'],
  'Threat': ['Menace', 'Tishio', 'Ameaça'],
  'Values': ['Valeurs', 'Thamani', 'Valores'],
  'Zones': ['Zones', 'Kanda', 'Zonas'],
  'Click a player or ball path to inspect · drag to orbit': [
    'Cliquez sur un joueur ou une trajectoire pour l’examiner · faites glisser pour tourner',
    'Bofya mchezaji au njia ya mpira kuikagua · buruta kuzungusha',
    'Clique num jogador ou trajetória para inspecionar · arraste para girar'],
  'Playback': ['Lecture', 'Uchezaji', 'Reprodução'],
  'Play': ['Lecture', 'Cheza', 'Reproduzir'],
  'Pause': ['Pause', 'Simamisha', 'Pausar'],
  'Back one frame': ['Une image en arrière', 'Rudi picha moja', 'Voltar um quadro'],
  'Forward one frame': ['Une image en avant', 'Songa picha moja', 'Avançar um quadro'],
  'Clip frame': ['Image du clip', 'Picha ya klipu', 'Quadro do clipe'],
  'Restart sequence': ['Relancer la séquence', 'Anza tukio upya', 'Reiniciar o lance'],
  'Playback speed': ['Vitesse de lecture', 'Kasi ya uchezaji', 'Velocidade'],
  'Voice notes on': ['Notes vocales activées', 'Maelezo ya sauti yamewashwa', 'Notas em voz ligadas'],
  'Voice notes off': ['Notes vocales désactivées', 'Maelezo ya sauti yamezimwa', 'Notas em voz desligadas'],
  'Sequences': ['Séquences', 'Matukio', 'Lances'],
  'Sidebar': ['Panneau', 'Paneli', 'Painel'],
  'Events': ['Actions', 'Matukio ya mpira', 'Ações'],
  'Coaching notes': ['Notes de coaching', 'Maelezo ya ukocha', 'Notas de treino'],
  'Match clip': ['Clip du match', 'Klipu ya mechi', 'Clipe da partida'],
  'From the tagged events': ['D’après les actions relevées', 'Kutoka kwenye matukio yaliyowekwa alama', 'A partir das ações marcadas'],
  'Read aloud when you press Play. Turn the voice off with the speaker button.': [
    'Lues à voix haute quand vous appuyez sur Lecture. Coupez la voix avec le bouton haut-parleur.',
    'Husomwa kwa sauti unapobonyeza Cheza. Zima sauti kwa kitufe cha spika.',
    'Lidas em voz alta quando você aperta Reproduzir. Desligue a voz no botão do alto-falante.'],
  'Your notes on this sequence': ['Vos notes sur cette séquence', 'Maelezo yako kuhusu tukio hili', 'Suas notas sobre este lance'],
  'Type coaching points here. They are saved in this browser only.': [
    'Notez vos points de coaching ici. Ils restent dans ce navigateur uniquement.',
    'Andika hoja za ukocha hapa. Zinahifadhiwa kwenye kivinjari hiki pekee.',
    'Escreva aqui os pontos de treino. Ficam salvos só neste navegador.'],
  'Saved in this browser only. Not shared with other viewers.': [
    'Enregistrées dans ce navigateur uniquement. Non partagées avec d’autres lecteurs.',
    'Zimehifadhiwa kwenye kivinjari hiki pekee. Hazishirikiwi na watazamaji wengine.',
    'Salvas só neste navegador. Não são compartilhadas com outras pessoas.'],
  'This browser is not allowing saved notes. Copy your text before closing.': [
    'Ce navigateur n’enregistre pas les notes. Copiez votre texte avant de fermer.',
    'Kivinjari hiki hakiruhusu kuhifadhi maelezo. Nakili maandishi yako kabla ya kufunga.',
    'Este navegador não permite salvar notas. Copie seu texto antes de fechar.'],
  'Load the match clip to watch it alongside the 3D pitch.': [
    'Chargez le clip du match pour le regarder à côté du terrain 3D.',
    'Pakia klipu ya mechi ili uitazame pamoja na uwanja wa 3D.',
    'Carregue o clipe da partida para assistir ao lado do campo 3D.'],
  'Load clip from this device': ['Charger le clip depuis cet appareil', 'Pakia klipu kutoka kifaa hiki', 'Carregar clipe deste aparelho'],
  'Load the match clip from your device and it plays in step with the timeline, frame for frame.': [
    'Chargez le clip du match depuis votre appareil : il suit la ligne de temps, image par image.',
    'Pakia klipu ya mechi kutoka kifaa chako nayo itacheza sambamba na mstari wa muda, picha kwa picha.',
    'Carregue o clipe da partida do seu aparelho e ele acompanha a linha do tempo, quadro a quadro.'],
  'That file could not be played here. Try an MP4 (H.264).': [
    'Ce fichier ne peut pas être lu ici. Essayez un MP4 (H.264).',
    'Faili hilo haliwezi kuchezwa hapa. Jaribu MP4 (H.264).',
    'Esse arquivo não pode ser reproduzido aqui. Tente um MP4 (H.264).'],
  '{name} loaded. It follows the timeline.': ['{name} chargé. Il suit la ligne de temps.', '{name} imepakiwa. Inafuata mstari wa muda.', '{name} carregado. Ele acompanha a linha do tempo.'],
  '{name} loaded, but it runs {a} s and the tags were made on a {b} s clip, so it will not line up.': [
    '{name} chargé, mais il dure {a} s et les actions ont été relevées sur un clip de {b} s : il ne sera pas synchronisé.',
    '{name} imepakiwa, lakini ina sekunde {a} na alama ziliwekwa kwenye klipu ya sekunde {b}, kwa hiyo haitalingana.',
    '{name} carregado, mas tem {a} s e as marcações foram feitas num clipe de {b} s, então não vai sincronizar.'],
  'The match clip is loading. Nothing to upload.': ['Le clip du match se charge. Rien à téléverser.', 'Klipu ya mechi inapakia. Hakuna cha kupakia.', 'O clipe da partida está carregando. Nada para enviar.'],
  'Loading the match clip… If it has not appeared in a few seconds, press Play.': ['Chargement du clip… S’il n’apparaît pas dans quelques secondes, appuyez sur Lecture.', 'Klipu inapakia… Isipoonekana baada ya sekunde chache, bonyeza Cheza.', 'Carregando o clipe… Se não aparecer em alguns segundos, aperte Reproduzir.'],
  'The match clip is not online with this copy of the page. Load it from your device and it plays in step with the timeline, frame for frame.': ['Le clip n’est pas en ligne avec cette copie de la page. Chargez-le depuis votre appareil : il suit la ligne de temps, image par image.', 'Klipu haipo mtandaoni pamoja na nakala hii ya ukurasa. Ipakie kutoka kifaa chako nayo itacheza sambamba na mstari wa muda, picha kwa picha.', 'O clipe não está on-line com esta cópia da página. Carregue do seu aparelho e ele acompanha a linha do tempo, quadro a quadro.'],
  // Legend and source
  'Ball path': ['Trajectoire du ballon', 'Njia ya mpira', 'Trajetória da bola'],
  '{name} ball path': ['Trajectoire du ballon, {name}', 'Njia ya mpira, {name}', 'Trajetória da bola, {name}'],
  'Carry': ['Conduite', 'Kubeba mpira', 'Condução'],
  'Duel or regain': ['Duel ou récupération', 'Pambano au kurejesha mpira', 'Disputa ou recuperação'],
  'Threat, low to high': ['Menace, de faible à forte', 'Tishio, kutoka chini hadi juu', 'Ameaça, de baixa a alta'],
  'About this analysis': ['À propos de cette analyse', 'Kuhusu uchambuzi huu', 'Sobre esta análise'],
  '{name} goal': ['But {name}', 'Goli la {name}', 'Gol de {name}'],
  'Threat: off': ['Menace : coupée', 'Tishio: limezimwa', 'Ameaça: desligada'],
  'Threat: {name}': ['Menace : {name}', 'Tishio: {name}', 'Ameaça: {name}'],
  'Threat added, {name}': ['Menace créée, {name}', 'Tishio lililoongezwa, {name}', 'Ameaça criada, {name}'],
  'Shot quality': ['Qualité du tir', 'Ubora wa shuti', 'Qualidade da finalização'],
  'No shot': ['Pas de tir', 'Hakuna shuti', 'Sem finalização'],
  'Tagged events': ['Actions relevées', 'Matukio yaliyowekwa alama', 'Ações marcadas'],
  'No. {n}': ['N° {n}', 'Na. {n}', 'Nº {n}'],
  'Goal': ['But', 'Bao', 'Gol'],
  'Saved': ['Arrêté', 'Limeokolewa', 'Defendida'],
  'Off target': ['Non cadré', 'Nje ya lango', 'Para fora'],
  'incomplete': ['manquée', 'haikufika', 'incompleto'],
  // Event names
  'Throw-in': ['Touche', 'Kurusha', 'Lateral'],
  'Pass': ['Passe', 'Pasi', 'Passe'],
  'Cross': ['Centre', 'Krosi', 'Cruzamento'],
  'Take-on': ['Dribble', 'Kupiga chenga', 'Drible'],
  'Shot': ['Tir', 'Shuti', 'Finalização'],
  'Clearance': ['Dégagement', 'Kuondoa hatari', 'Afastamento'],
  'Recovery': ['Récupération', 'Kurejesha mpira', 'Recuperação'],
  'Tackle': ['Tacle', 'Kukaba', 'Desarme'],
  'Keeper claim': ['Prise du gardien', 'Kipa adaka', 'Defesa do goleiro'],
  'Keeper kick': ['Relance du gardien', 'Kipa apiga mpira', 'Tiro do goleiro'],
  // Event codes (international event-data convention)
  'Pass (1), throw-in': ['Passe (1), touche', 'Pasi (1), kurusha', 'Passe (1), lateral'],
  'Pass (1)': ['Passe (1)', 'Pasi (1)', 'Passe (1)'],
  'Pass (1), cross': ['Passe (1), centre', 'Pasi (1), krosi', 'Passe (1), cruzamento'],
  'Carry (derived)': ['Conduite (déduite)', 'Kubeba mpira (kimekokotolewa)', 'Condução (derivada)'],
  'Take On (3)': ['Dribble (3)', 'Kupiga chenga (3)', 'Drible (3)'],
  'Goal (16)': ['But (16)', 'Bao (16)', 'Gol (16)'],
  'Clearance (12)': ['Dégagement (12)', 'Kuondoa hatari (12)', 'Afastamento (12)'],
  'Ball recovery (49)': ['Récupération (49)', 'Kurejesha mpira (49)', 'Recuperação (49)'],
  'Tackle (7)': ['Tacle (7)', 'Kukaba (7)', 'Desarme (7)'],
  'Claim (11)': ['Prise (11)', 'Kudaka (11)', 'Defesa (11)'],
  'Pass (1), long ball': ['Passe (1), ballon long', 'Pasi (1), mpira mrefu', 'Passe (1), bola longa'],
  'Attempt saved (15)': ['Tir arrêté (15)', 'Shuti limeokolewa (15)', 'Finalização defendida (15)'],
  'Miss (13)': ['Tir manqué (13)', 'Shuti limekosa (13)', 'Finalização para fora (13)'],
  // Inspect card
  'Start': ['Départ', 'Mwanzo', 'Início'],
  'End': ['Arrivée', 'Mwisho', 'Fim'],
  'Distance': ['Distance', 'Umbali', 'Distância'],
  'zone {z}': ['zone {z}', 'kanda {z}', 'zona {z}'],
  ' (fixed value)': [' (valeur fixe)', ' (thamani isiyobadilika)', ' (valor fixo)'],
  ', not credited': [', non comptée', ', haijahesabiwa', ', não creditada'],
  'Threat here': ['Menace ici', 'Tishio hapa', 'Ameaça aqui'],
  'Clicked point': ['Point cliqué', 'Sehemu uliyobofya', 'Ponto clicado'],
  '{n} m up': ['{n} m de haut', 'mita {n} juu', '{n} m de altura'],
  'Close': ['Fermer', 'Funga', 'Fechar'],
  'Pressure on the ball': ['Pression sur le porteur', 'Shinikizo kwa mwenye mpira', 'Pressão na bola'],
  'high': ['forte', 'juu', 'alta'],
  'medium': ['moyenne', 'wastani', 'média'],
  'low': ['faible', 'chini', 'baixa'],
  '1 opponent within 5 m, nearest about {m} m. Read from the frame by eye.': [
    '1 adversaire à moins de 5 m, le plus proche à environ {m} m. Lu à l’œil sur l’image.',
    'Mpinzani 1 ndani ya mita 5, aliye karibu zaidi takriban mita {m}. Imesomwa kwa macho kwenye picha.',
    '1 adversário a menos de 5 m, o mais próximo a cerca de {m} m. Lido a olho na imagem.'],
  '{n} opponents within 5 m, nearest about {m} m. Read from the frame by eye.': [
    '{n} adversaires à moins de 5 m, le plus proche à environ {m} m. Lu à l’œil sur l’image.',
    'Wapinzani {n} ndani ya mita 5, aliye karibu zaidi takriban mita {m}. Imesomwa kwa macho kwenye picha.',
    '{n} adversários a menos de 5 m, o mais próximo a cerca de {m} m. Lido a olho na imagem.'],
  'The surrounding players are out of shot at this moment. The ring marks the 5 m zone around the ball.': [
    'Les joueurs autour sont hors champ à ce moment. Le cercle marque la zone de 5 m autour du ballon.',
    'Wachezaji wa karibu hawaonekani kwenye picha wakati huu. Duara linaonyesha eneo la mita 5 kuzunguka mpira.',
    'Os jogadores ao redor estão fora da imagem neste momento. O anel marca a zona de 5 m em volta da bola.'],
  'Watch the analysis film': ['Voir le film d’analyse', 'Tazama filamu ya uchambuzi', 'Ver o filme de análise'],
  // Voice
  'Read aloud in a {voice} voice when you press Play.': [
    'Lues à voix haute avec une voix {voice} quand vous appuyez sur Lecture.',
    'Husomwa kwa sauti ya {voice} unapobonyeza Cheza.',
    'Lidas em voz alta com uma voz {voice} quando você aperta Reproduzir.'],
  'Read aloud when you press Play, using this device’s {voice} voice.': [
    'Lues à voix haute quand vous appuyez sur Lecture, avec la voix {voice} de cet appareil.',
    'Husomwa kwa sauti unapobonyeza Cheza, kwa sauti ya {voice} ya kifaa hiki.',
    'Lidas em voz alta quando você aperta Reproduzir, com a voz {voice} deste aparelho.'],
  'This device has no {language} voice, so the notes are shown as subtitles only.': [
    'Cet appareil n’a pas de voix en français : les notes s’affichent en sous-titres uniquement.',
    'Kifaa hiki hakina sauti ya Kiswahili, kwa hiyo maelezo yanaonyeshwa kama manukuu pekee.',
    'Este aparelho não tem voz em português, então as notas aparecem só como legendas.'],
  'This browser cannot read the notes aloud.': [
    'Ce navigateur ne peut pas lire les notes à voix haute.',
    'Kivinjari hiki hakiwezi kusoma maelezo kwa sauti.',
    'Este navegador não consegue ler as notas em voz alta.'],
  // About this analysis
  'Match': ['Match', 'Mechi', 'Partida'],
  'Timing': ['Minutage', 'Muda', 'Tempo'],
  'The footage has no match clock or scoreboard, so every time on this page is minutes and seconds into the clip, not the match minute.': [
    'Les images n’affichent ni chrono ni score : chaque temps sur cette page est en minutes et secondes dans le clip, pas la minute du match.',
    'Picha hazina saa ya mechi wala ubao wa matokeo, kwa hiyo kila muda kwenye ukurasa huu ni dakika na sekunde ndani ya klipu, si dakika ya mechi.',
    'As imagens não mostram relógio nem placar, então cada tempo nesta página é minutos e segundos do clipe, não o minuto da partida.'],
  'Footage': ['Images', 'Picha za video', 'Imagens'],
  'Data': ['Données', 'Data', 'Dados'],
  'We tagged {n} events across {s} sequences on a 105 × 68 m pitch.': [
    'Nous avons relevé {n} actions sur {s} séquences, sur un terrain de 105 × 68 m.',
    'Tuliweka alama kwenye matukio {n} katika matukio makuu {s}, kwenye uwanja wa mita 105 × 68.',
    'Marcamos {n} ações em {s} lances, num campo de 105 × 68 m.'],
  'Players are identified by shirt number.': ['Les joueurs sont identifiés par leur numéro de maillot.', 'Wachezaji wanatambuliwa kwa namba za jezi.', 'Os jogadores são identificados pelo número da camisa.'],
  'Threat and xG': ['Menace et xG', 'Tishio na xG', 'Ameaça e xG'],
  'The threat surface shows how likely possession in each area is to lead to a goal, rising toward the penalty box, and lifts where the selected team built threat in the sequence on screen. Shot quality (xG) comes from shot distance and goal angle.': [
    'La surface de menace montre la probabilité qu’une possession dans chaque zone mène à un but, plus forte près de la surface, et se soulève là où l’équipe choisie a créé du danger dans la séquence affichée. La qualité du tir (xG) vient de la distance et de l’angle de tir.',
    'Ramani ya tishio inaonyesha uwezekano wa umiliki katika kila eneo kuzaa bao, ikiongezeka kuelekea eneo la penalti, na inainuka pale timu iliyochaguliwa ilijenga tishio katika tukio lililo kwenye skrini. Ubora wa shuti (xG) unatokana na umbali wa shuti na pembe ya goli.',
    'A superfície de ameaça mostra a chance de a posse em cada área virar gol, crescendo perto da grande área, e se eleva onde o time escolhido criou perigo no lance na tela. A qualidade da finalização (xG) vem da distância e do ângulo do chute.'],
  'Next': ['Suite', 'Hatua inayofuata', 'Próximo passo'],
  'Full-match footage lets us extend this to every possession and every player on the pitch.': [
    'Avec les images du match complet, nous étendons l’analyse à chaque possession et à chaque joueur.',
    'Picha za mechi nzima zinatuwezesha kupanua uchambuzi huu kwa kila umiliki na kila mchezaji uwanjani.',
    'Com as imagens da partida inteira, ampliamos a análise para cada posse e cada jogador em campo.'],
  'Positions were placed by eye from the footage (tagged by eye, not by the automated tagger), so treat them as accurate to about 5 m. Threat and xG are illustrative.': [
    'Les positions ont été placées à l’œil à partir des images (relevé à l’œil, pas par l’outil automatique) : précision d’environ 5 m. Menace et xG sont indicatifs.',
    'Nafasi ziliwekwa kwa macho kutoka kwenye picha (alama kwa macho, si kwa mfumo wa kiotomatiki), kwa hiyo usahihi ni takriban mita 5. Tishio na xG ni makadirio ya kuelezea.',
    'As posições foram marcadas a olho a partir das imagens (marcação a olho, não pela ferramenta automática), com precisão de cerca de 5 m. Ameaça e xG são ilustrativos.'],
  'Tagging': ['Relevé', 'Uwekaji alama', 'Marcação'],
  'clip {t}': ['clip {t}', 'klipu {t}', 'clipe {t}'],
  'frame {n}': ['image {n}', 'picha {n}', 'quadro {n}'],
};

export function t(en: string, vars: Record<string, string | number> = {}): string {
  let s = en;
  if (LANG !== 'en') {
    const row = D[en];
    const i = { fr: 0, sw: 1, pt: 2 }[LANG];
    if (!row || !row[i]) throw new Error(`No ${LANG} wording for: ${en}`);
    s = row[i];
  }
  return s.replace(/\{(\w+)\}/g, (_, k: string) => String(vars[k] ?? ''));
}

const ATTRS = ['aria-label', 'placeholder', 'title'];
/** Translate the page's own markup: text nodes and labelled attributes, matched on the exact English. */
export function translateDom(root: HTMLElement): void {
  document.documentElement.lang = HTML_LANG;
  if (LANG === 'en') return;
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const raw = n.nodeValue ?? '';
    const key = raw.replace(/\s+/g, ' ').trim();
    if (key && /[A-Za-z]{2}/.test(key) && D[key]) n.nodeValue = raw.replace(raw.trim(), t(key));
  }
  root.querySelectorAll<HTMLElement>('*').forEach((el) => {
    for (const a of ATTRS) {
      const v = el.getAttribute(a);
      if (v && D[v]) el.setAttribute(a, t(v));
    }
  });
}

/** Keys the static markup uses, checked by the build so no English is left on a translated page. */
export const DICTIONARY_KEYS = Object.keys(D);
