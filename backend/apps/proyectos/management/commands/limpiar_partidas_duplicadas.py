"""
Audita y limpia partidas presupuestarias (y fuentes de financiamiento) duplicadas.

Uso:
    python manage.py limpiar_partidas_duplicadas           # Solo reporta (dry-run)
    python manage.py limpiar_partidas_duplicadas --apply   # Elimina duplicados en BD
"""
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.proyectos.models import FuenteFinanciamiento, PartidaPresupuestaria


def _clave_fuente(fuente):
    if not fuente:
        return None
    return (fuente.fuente, fuente.monto, (fuente.descripcion or '').strip().lower())


def _clave_partida(partida):
    return (
        partida.proyecto_id,
        partida.categoria or '',
        partida.tipo_recurso or '',
        (partida.descripcion or '').strip().lower(),
        (partida.unidad or '').strip().lower(),
        partida.cantidad,
        partida.costo_unitario,
        partida.orden,
        _clave_fuente(partida.fuente),
    )


class Command(BaseCommand):
    help = 'Detecta y elimina partidas presupuestarias y fuentes duplicadas (INC-003).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--apply',
            action='store_true',
            help='Aplica la limpieza en base de datos. Sin este flag solo reporta.',
        )

    def handle(self, *args, **options):
        apply_changes = options['apply']
        partidas = list(
            PartidaPresupuestaria.objects
            .select_related('proyecto', 'fuente')
            .order_by('proyecto_id', 'id')
        )

        grupos_partidas = defaultdict(list)
        for partida in partidas:
            grupos_partidas[_clave_partida(partida)].append(partida)

        duplicados_partidas = [g for g in grupos_partidas.values() if len(g) > 1]
        if not duplicados_partidas:
            self.stdout.write(self.style.SUCCESS('No se encontraron partidas presupuestarias duplicadas.'))
        else:
            self.stdout.write(
                f'Se encontraron {len(duplicados_partidas)} grupo(s) de partidas duplicadas:'
            )
            for grupo in duplicados_partidas:
                referencia = grupo[0]
                self.stdout.write(
                    f'  - Proyecto #{referencia.proyecto_id}: "{referencia.descripcion}" '
                    f'(S/ {referencia.monto_presupuestado}) x{len(grupo)}'
                )

        if not apply_changes:
            self.stdout.write(self.style.WARNING('Modo dry-run: no se modificó la base de datos.'))
            return

        eliminadas_partidas = 0
        eliminadas_fuentes = 0
        proyectos_afectados = set()

        with transaction.atomic():
            for grupo in duplicados_partidas:
                # Conserva la partida con mayor monto_ejecutado (o la más antigua si empatan).
                ordenadas = sorted(grupo, key=lambda p: (-p.monto_ejecutado, p.id))
                conservar = ordenadas[0]
                sobrantes = ordenadas[1:]
                proyectos_afectados.add(conservar.proyecto_id)

                ids_borrar = [p.id for p in sobrantes]
                eliminadas_partidas += PartidaPresupuestaria.objects.filter(id__in=ids_borrar).delete()[0]

            # Consolida fuentes de financiamiento duplicadas que quedaron huérfanas o repetidas
            fuentes = list(
                FuenteFinanciamiento.objects
                .filter(proyecto_id__in=proyectos_afectados)
                .order_by('proyecto_id', 'id')
            )
            grupos_fuentes = defaultdict(list)
            for fuente in fuentes:
                clave = (fuente.proyecto_id, fuente.fuente, fuente.monto, (fuente.descripcion or '').strip().lower())
                grupos_fuentes[clave].append(fuente)

            for grupo in grupos_fuentes.values():
                if len(grupo) <= 1:
                    continue
                conservar = grupo[0]
                sobrantes = grupo[1:]
                sobrantes_ids = [f.id for f in sobrantes]
                PartidaPresupuestaria.objects.filter(fuente_id__in=sobrantes_ids).update(fuente=conservar)
                eliminadas_fuentes += FuenteFinanciamiento.objects.filter(id__in=sobrantes_ids).delete()[0]

        self.stdout.write(self.style.SUCCESS(
            f'Limpieza completada: {eliminadas_partidas} partida(s) y '
            f'{eliminadas_fuentes} fuente(s) duplicada(s) eliminadas.'
        ))
