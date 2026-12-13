// Built-in suggestion list, used when the RxNorm source is switched off.
export const MEDICINES = `Acetaminophen, Acyclovir, Albuterol, Alendronate, Allopurinol, Alprazolam, Amiodarone, Amitriptyline,
Amlodipine, Amoxicillin, Amoxicillin/Clavulanate, Apixaban, Aripiprazole, Aspirin, Atenolol, Atorvastatin,
Azithromycin, Baclofen, Benazepril, Bisoprolol, Bupropion, Buspirone, Candesartan, Captopril, Carbamazepine,
Carvedilol, Cefalexin, Cefuroxime, Celecoxib, Cetirizine, Chlorthalidone, Cipro, Ciprofloxacin, Citalopram,
Clarithromycin, Clindamycin, Clonazepam, Clonidine, Clopidogrel, Codeine, Colchicine, Cyclobenzaprine,
Dabigatran, Dapagliflozin, Desloratadine, Dexamethasone, Diazepam, Diclofenac, Digoxin, Diltiazem,
Diphenhydramine, Donepezil, Doxazosin, Doxycycline, Duloxetine, Empagliflozin, Enalapril, Escitalopram,
Esomeprazole, Estradiol, Ezetimibe, Famotidine, Febuxostat, Fenofibrate, Fexofenadine, Finasteride,
Fluconazole, Fluoxetine, Fluticasone, Folic acid, Furosemide, Gabapentin, Gemfibrozil, Glimepiride, Glipizide,
Glyburide, Haloperidol, Hydralazine, Hydrochlorothiazide, Hydrocodone, Hydroxychloroquine, Hydroxyzine,
Ibuprofen, Indapamide, Insulin glargine, Insulin lispro, Irbesartan, Isosorbide mononitrate, Ketoconazole,
Ketorolac, Labetalol, Lamotrigine, Lansoprazole, Letrozole, Levetiracetam, Levocetirizine, Levofloxacin,
Levothyroxine, Linagliptin, Liraglutide, Lisinopril, Lithium, Loratadine, Lorazepam, Losartan, Lovastatin,
Meclizine, Meloxicam, Memantine, Metformin, Methadone, Methotrexate, Methylprednisolone, Metoclopramide,
Metoprolol, Metronidazole, Mirtazapine, Montelukast, Morphine, Naproxen, Nebivolol, Nifedipine, Nitrofurantoin,
Nitroglycerin, Nortriptyline, Olanzapine, Olmesartan, Omeprazole, Ondansetron, Oxycodone, Pantoprazole,
Paracetamol, Paroxetine, Penicillin V, Phenytoin, Pioglitazone, Potassium chloride, Pravastatin, Prednisolone,
Prednisone, Pregabalin, Propranolol, Quetiapine, Quinapril, Ramipril, Ranitidine, Rivaroxaban, Rosuvastatin,
Salbutamol, Semaglutide, Sertraline, Sildenafil, Simvastatin, Sitagliptin, Spironolactone, Sumatriptan,
Tadalafil, Tamsulosin, Telmisartan, Terbinafine, Tizanidine, Topiramate, Tramadol, Trazodone, Triamterene,
Valacyclovir, Valsartan, Venlafaxine, Verapamil, Vitamin B12, Vitamin D3, Warfarin, Zolpidem`
  .split(",")
  .map((s) => s.trim())
  .filter(Boolean);
