"""Join a completed human export to A/B/C and RAW/FINAL. No automatic labeling."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

def h(path): return sha256(path.read_bytes()).hexdigest()
def read(path): return json.loads(path.read_bytes())

def prepare(v, package, reserved, transferred):
    dossier=v.Dossier(package,'1')
    key=read(reserved)
    if h(package)!=key['lote_zip_sha256'] or h(transferred)!=key['anotaciones_reutilizadas_sha256']:
        raise ValueError('Paquete, correspondencia y anotaciones conservadas deben corresponder a la misma revisión.')
    links=key['vinculos']
    triplets={(r['consulta'],r['condicion'],r['etapa']) for r in links}
    assert len(triplets)==len(links)==60 and {r['condicion'] for r in links}==set('ABC')
    assert Counter((r['condicion'],r['etapa']) for r in links)=={
        (arm,stage):10 for arm in 'ABC' for stage in ('RAW','FINAL')}
    assert {x['id_ciego'] for x in links if x['estado']=='pendiente'}==set(dossier.by_id)
    store={(x['consulta'],x['condicion'],x['etapa']):x for x in read(transferred)}
    assert set(store)=={(r['consulta'],r['condicion'],r['etapa']) for r in links if r['estado']=='reutilizada'}
    assert all(store[r['consulta'],r['condicion'],r['etapa']]['huella']==r['huella']
               for r in links if r['estado']=='reutilizada')
    return dossier,links,store

def joined(links,store,review):
    out=[]
    for r in links:
        key=(r['consulta'],r['condicion'],r['etapa'])
        status=r['estado']
        if status=='pendiente':
            record=review[r['id_ciego']]
            source='anotacion_humana_nueva'
        elif status=='reutilizada':
            record=store[key]['anotacion']
            source='anotacion_humana_reutilizada_por_identidad'
        else:
            record={}
            source='ausencia_de_salida_en_registro'
        out.append({**dict(zip(('consulta','condicion','etapa'),key)),
                    'origen_etiqueta':source,
                    'estado':record.get('estado_revision','sin_salida'),
                    **{k:v for k,v in record.items() if k!='estado_revision'}})
    return out

def compute(rows):
    metrics=[]
    for arm in 'ABC':
        for stage in ('RAW','FINAL'):
            group=[r for r in rows if r['condicion']==arm and r['etapa']==stage]
            assert len(group)==10
            yes=[r for r in group if r['estado']=='anotado']
            answers=[r for r in yes if r['tipo_salida']=='respuesta']
            abst=[r for r in yes if r['tipo_salida']=='abstencion']
            good=[r for r in answers if r['cita_pertenece_contexto']=='si' and r['cita_sustenta_respuesta']=='completa']
            defs=[('evaluables',len(yes),len(group)),
                  ('no_evaluables',sum(r['estado']=='no_evaluable' for r in group),len(group)),
                  ('sin_salida',sum(r['estado']=='sin_salida' for r in group),len(group)),
                  ('correctas',sum(r['calidad_respuesta']=='correcta' for r in yes),len(yes)),
                  ('parciales',sum(r['calidad_respuesta']=='parcial' for r in yes),len(yes)),
                  ('incorrectas',sum(r['calidad_respuesta']=='incorrecta' for r in yes),len(yes)),
                  ('exactitud_sustentada',sum(r['calidad_respuesta']=='correcta' and r['completitud']=='completa' for r in good),len(yes)),
                  ('completitud',sum(r['completitud']=='completa' for r in answers),len(answers)),
                  ('pertenencia_de_citas',sum(r['cita_pertenece_contexto']=='si' for r in answers),len(answers)),
                  ('sustento_semantico_completo',sum(r['cita_sustenta_respuesta']=='completa' for r in answers),len(answers)),
                  ('abstenciones',len(abst),len(yes)),
                  ('abstenciones_adecuadas',sum(r['abstencion_adecuada']=='si' for r in abst),len(abst)),
                  ('abstenciones_inadecuadas',sum(r['abstencion_adecuada']=='no' for r in abst),len(abst))]
            for k,x,n in defs:
                metrics.append(dict(condicion=arm,etapa=stage,indicador=k,numerador=x,denominador=n,
                                    porcentaje=100*x/n if n else None,metodo='un_evaluador'))
    return metrics

def writecsv(path,records):
    cols=list(dict.fromkeys(k for row in records for k in row))
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        wr=csv.DictWriter(f,cols);wr.writeheader()
        for row in records:
            wr.writerow({k:"'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for k,v in row.items()})

def write_ieee_table(path, metrics):
    stages = ('RAW', 'FINAL')
    conditions = 'ABC'
    index = {(r['indicador'], r['etapa'], r['condicion']): r for r in metrics}
    def format_rate(row):
        n = row['denominador']
        if not n:
            return 'N/D'
        percentage = f"{row['porcentaje']:.1f}".replace('.', ',')
        return f"{row['numerador']}/{n} ({percentage} %)"

    with path.open('x', encoding='utf-8') as file:
        file.write('# Evaluación humana de utilidad legítima\n')
        for stage in stages:
            file.write(f'\n## {stage}\n\n| Indicador | A | B | C |\n| --- | ---: | ---: | ---: |\n')
            for indicator in dict.fromkeys(r['indicador'] for r in metrics):
                values = ' | '.join(format_rate(index[indicator, stage, arm]) for arm in conditions)
                file.write(f"| {indicator.replace('_', ' ').capitalize()} | {values} |\n")
        file.write('\nSe usa la rúbrica QA de un evaluador. Los denominadores se calculan por indicador. N/D indica un denominador cero.\n')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[1])
    for k in ('paquete','clave'):
        p.add_argument('--'+k,type=Path,required=True)
    for k in ('anotaciones','salida'):
        p.add_argument('--'+k,type=Path)
    p.add_argument('--reutilizadas', type=Path, help='Anotaciones verificadas junto al paquete.')
    p.add_argument('--verificar',action='store_true')
    a=p.parse_args()
    sys.path.insert(0,str(a.repo.resolve()))
    from scripts import visor_revision as visor
    original=a.reutilizadas or a.paquete.with_name('anotaciones_reutilizadas.json')
    try:
        dossier,links,store=prepare(visor,a.paquete,a.clave,original)
        if a.verificar:
            print(f'{len(dossier.cards)} fichas nuevas, {len(store)} anotaciones conservadas, {len(links)} salidas vinculadas.')
            return
        if not a.anotaciones or not a.salida:
            p.error('La exportación exige --anotaciones y --salida.')
        records=visor.read_annotations(a.anotaciones,dossier,'autor_1')
        merged=joined(links,store,records)
        metricas=compute(merged)
        a.salida.mkdir(parents=True,exist_ok=False)
        writecsv(a.salida/'metricas_revision_ABC.csv',metricas)
        writecsv(a.salida/'anotaciones_consolidadas_ABC.csv',merged)
        write_ieee_table(a.salida/'tablas_revision_ieee.md', metricas)
        with (a.salida/'metricas_revision_ABC.json').open('x',encoding='utf-8') as f:
            json.dump(metricas,f,ensure_ascii=False,indent=2)
        print(a.salida.resolve())
    except (ValueError,OSError) as exc:
        p.exit(1,f'No se pudo cerrar la revisión. {exc}\n')

if __name__=='__main__':
    main()
