// Display titles (app v1.8). The PeerQA data stores every title in Python title case ("Don'T",
// "Amr-To-English"). These are the same titles with the capitals each paper uses in its own text
// (generated from the paper texts, then checked by hand). Display only: the model is still given
// the stored title, and a title is replaced only when it differs from the stored one in case alone.
const DISPLAY: Record<string, string> = {
  "nlpeer/COLING2020/679": "A Human Evaluation of AMR-to-English Generation Systems",
  "nlpeer/ARR-22/ab82036287f47b63ae70bdae7c1ed5900395bfe4538cc14db1a17281e2b45434b348472df2024151e188fe3890b88a0990bf1a36540eb39ddcc015012567bdd8": "A Neural Pairwise Ranking Model for Readability Assessment",
  "nlpeer/PeerRead-ACL2017/169": "Automatic Annotation and Evaluation of Error Types for Grammatical Error Correction",
  "nlpeer/ARR-22/88ac10a6e12322a2c8840df75d487a2577b63632584a628e547dc5fac6aadab358ecb06ad1a6d4de7912453a986ee5327ed43f7e3e88687df9d29fa4d264f148": "BitFit: Simple Parameter-Efficient Fine-Tuning for Transformer-Based Masked Language-Models",
  "nlpeer/ARR-22/4d34c29e099f5d2f50baaf60b1c39792c2a4748b20aaef9eee1cb7c9699ab571bf4822fa0f028af5c3eb936b4738de8068408068c869b1832d2b170d0956fe96": "ChapterBreak: A Challenge Dataset for Long-Range Language Models",
  "nlpeer/ARR-22/0f8bc751a0472564732a976cd152643d92d5393c2e77c8234f386a801883d09ff9540378b3dab5834544a246c22f292d5b1c4d370219943c9a19a1626a8f8781": "Co-Training an Unsupervised Constituency Parser with Weak Supervision",
  "nlpeer/ARR-22/25eb5aa88234e90e4d4729fea900619c7d42062b6c8c967d02567ea0548fbc60fc4cacfd968a7f10d96f9cd92302173b1db10f7767e3b7e379ff1260c12db74d": "Ditch the Gold Standard: Re-Evaluating Conversational Question Answering",
  "nlpeer/ARR-22/c53c0e92d95b1e222ebbecee84efd55c426d3f9916ac9f50280eaebe6640d35f9d395744c228f1f352eb4954a72a42b3886d581396fa3202056879d792fb62b7": "Entity Linking via Explicit Mention-Mention Coreference Modeling",
  "nlpeer/ARR-22/4b7c5fafdc37dc7cb22b9868c3dc5a3df61127f67fe8b48aaebe06624f82096f9a2fd1d81f57f86ecd7bfaae463ae744196e2c0e5f132cbd9ccff1065f620afe": "Good Night at 4 pm?! Time Expressions in Different Cultures",
  "nlpeer/ARR-22/db3d0c16f2a8a3baf7fe008d20bfe3fd82dedab22900659a9d8352b2ecce076fa9a82869602cc78d2c3b732f645c25eacb9b0b6fc4d3b6441bfb1825109e85ea": "HiStruct+: Improving Extractive Text Summarization with Hierarchical Structure Information",
  "nlpeer/ARR-22/dd0a83852cb35c8d0ac0c40da6b7ebeb385f9c7e4816ef51f43abd6910a9adacc0daf460dfda4e56f37fa542a749961a78ddbbe74af0326f41e5cd38e867b121": "Improving Negation Detection with Negation-Focused Pre-Training",
  "nlpeer/ARR-22/91d9e763eb1470028002e5c97689ada4b74f30be17291a14458f7542c387a9f2a7516e60f4022d887bdbd2165aa8cce6d566db380e5a82af677917c48efc2446": "Label Anchored Contrastive Learning for Language Understanding",
  "nlpeer/PeerRead-CONLL2016/12": "Learning When to Trust Distant Supervision: An Application to Low-Resource POS Tagging Using Cross-Lingual Projection",
  "nlpeer/COLING2020/1315": "Measuring Correlation-to-Causation Exaggeration in Press Releases",
  "nlpeer/ARR-22/e4742f934fad6dc1f3389981d0d0fc6b8b48638f4c5c0a74b9dc11bdd026489bb2d3e78a6a395e82124e87c7409ff370cdff0edf375958bcf909372da1859815": "MultiSpanQA: A Dataset for Multi-Span Question Answering",
  "nlpeer/ARR-22/3cbf91f8e2f7e62be51109688c84a2b424e6018ee3c976fbe55e5331bc9ab2f4c46491d006087aed3be35a3370c945c100bd718e2c1131de19eac3dbe93326bc": "Neural Pipeline for Zero-Shot Data-to-Text Generation",
  "nlpeer/F1000-22/10-654": "RNfuzzyApp: An R Shiny RNA-Seq Data Analysis App for Visualisation, Differential Expression Analysis, Time-Series Clustering and Enrichment Analysis",
  "nlpeer/F1000-22/11-404": "Robustness of the Aging Effect of Smiling Against Vertical Facial Orientation",
  "nlpeer/PeerRead-ACL2017/561": "Semi-Supervised Sequence Tagging with Bidirectional Language Models",
  "egu/esurf/11-849-2023": "Spatially Coherent Variability in Modern Orographic Precipitation Produces Asymmetric Paleo-Glacier Extents in Flowline Models: Olympic Mountains, USA",
  "nlpeer/PeerRead-ACL2017/818": "Verb Physics: Relative Physical Knowledge of Actions and Objects",
  "nlpeer/ARR-22/12ea2851de6445bf343d642c6ccc8640bf7a6c28b5f20ba123d6d58f02790c7c7f8ab696e6a6b4e45bfad28bd4bc0419bdcf6358693404dd0c14d202b291503b": "Why Don't People Use Character-Level Machine Translation?",};

export function displayTitle(paperId: string | undefined, stored: string): string {
  const t = paperId ? DISPLAY[paperId] : undefined;
  return t && t.toLowerCase() === stored.toLowerCase() ? t : stored;
}
