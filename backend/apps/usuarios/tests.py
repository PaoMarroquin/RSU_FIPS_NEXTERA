"""
Pruebas del módulo de usuarios: alta con contraseña inicial, cambio de
contraseña desde Configuración y estadísticas del dashboard del Administrador.

El resto de permisos por rol se prueba en apps/planificacion/tests.py y
apps/proyectos/tests.py, donde se crean usuarios de cada rol.

Conecta con:
- apps/usuarios/views.py y serializers.py: comportamiento bajo prueba.
"""
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Rol, Usuario


class UsuariosAPITests(APITestCase):

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            correo_institucional='admin.test@unsa.edu.pe', password='Admin1234!',
            nombres='Admin', rol=Rol.objects.get(nombre=Rol.ADMINISTRADOR))
        self.rol_docente = Rol.objects.get(nombre=Rol.DOCENTE)

    def test_sin_contrasena_la_inicial_es_el_correo(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(reverse('usuario-list'), {
            'nombres': 'Nuevo', 'correo_institucional': 'nuevo.docente@unsa.edu.pe',
            'rol': self.rol_docente.pk,
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        usuario = Usuario.objects.get(correo_institucional='nuevo.docente@unsa.edu.pe')
        self.assertTrue(usuario.check_password('nuevo.docente@unsa.edu.pe'))

    def test_si_se_indica_contrasena_se_usa_esa(self):
        self.client.force_authenticate(user=self.admin)
        self.client.post(reverse('usuario-list'), {
            'nombres': 'Otro', 'correo_institucional': 'otro.docente@unsa.edu.pe',
            'password': 'ClaveSegura1', 'rol': self.rol_docente.pk,
        }, format='json')
        usuario = Usuario.objects.get(correo_institucional='otro.docente@unsa.edu.pe')
        self.assertTrue(usuario.check_password('ClaveSegura1'))

    def test_cambiar_contrasena(self):
        self.client.force_authenticate(user=self.admin)
        url = reverse('usuario-cambiar-password')
        response = self.client.post(url, {'password_actual': 'incorrecta', 'password_nueva': 'NuevaClave9'},
                                    format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        response = self.client.post(url, {'password_actual': 'Admin1234!', 'password_nueva': 'NuevaClave9'},
                                    format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password('NuevaClave9'))

    def test_estadisticas_solo_para_administrador(self):
        docente = Usuario.objects.create_user(
            correo_institucional='doc.stats@unsa.edu.pe', password='x' * 8,
            nombres='Doc', rol=self.rol_docente)
        url = reverse('usuario-estadisticas')

        self.client.force_authenticate(user=docente)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin)
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        por_rol = {fila['rol']: fila['total'] for fila in response.data['por_rol']}
        self.assertEqual(por_rol[Rol.DOCENTE], 1)
        self.assertEqual(por_rol[Rol.ADMINISTRADOR], 1)
        self.assertEqual(por_rol[Rol.JEFATURA], 0)

    def test_detalle_trae_la_estructura_academica_y_editar_no_la_borra(self):
        """BUG-020: el formulario de edicion precarga con el detalle y no debe perder datos."""
        from .models import Facultad, EscuelaProfesional, DepartamentoAcademico
        facultad = Facultad.objects.create(nombre='Facultad Prueba', codigo='FPR')
        escuela = EscuelaProfesional.objects.create(nombre='Escuela Prueba', codigo='EPR', facultad=facultad)
        departamento = DepartamentoAcademico.objects.create(
            nombre='Departamento Prueba', codigo='DPR', facultad=facultad)
        usuario = Usuario.objects.create_user(
            correo_institucional='editado@unsa.edu.pe', password='Clave1234!', nombres='Editado',
            rol=self.rol_docente, facultad=facultad, escuela=escuela, departamento=departamento)
        self.client.force_authenticate(user=self.admin)
        url = reverse('usuario-detail', args=[usuario.pk])

        data = self.client.get(url).data
        self.assertEqual((data['rol'], data['facultad'], data['escuela'], data['departamento']),
                         (self.rol_docente.pk, facultad.pk, escuela.pk, departamento.pk))
        self.assertEqual(data['escuela_nombre'], 'Escuela Prueba')
        self.assertEqual(data['departamento_nombre'], 'Departamento Prueba')

        response = self.client.patch(url, {'estado': 'inactivo'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        usuario.refresh_from_db()
        self.assertEqual((usuario.estado, usuario.facultad_id, usuario.escuela_id, usuario.departamento_id),
                         ('inactivo', facultad.pk, escuela.pk, departamento.pk))

    def test_crear_usuario_sin_rol_es_rechazado(self):
        """INC-001: no se debe permitir crear usuarios sin rol via API."""
        self.client.force_authenticate(user=self.admin)
        url = reverse('usuario-list')

        sin_rol = self.client.post(url, {
            'nombres': 'Sin Rol',
            'correo_institucional': 'sin.rol1@unsa.edu.pe',
        }, format='json')
        self.assertEqual(sin_rol.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('rol', sin_rol.data['errors'])

        rol_nulo = self.client.post(url, {
            'nombres': 'Rol Nulo',
            'correo_institucional': 'sin.rol2@unsa.edu.pe',
            'rol': None,
        }, format='json')
        self.assertEqual(rol_nulo.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('rol', rol_nulo.data['errors'])
        self.assertFalse(Usuario.objects.filter(correo_institucional='sin.rol1@unsa.edu.pe').exists())
        self.assertFalse(Usuario.objects.filter(correo_institucional='sin.rol2@unsa.edu.pe').exists())

    def test_administrador_no_staff_puede_asignar_rol(self):
        """INC-001: quien tiene rol Administrador (sin is_staff) debe poder asignar roles."""
        usuario = Usuario.objects.create_user(
            correo_institucional='pendiente.rol@unsa.edu.pe', password='Clave1234!', nombres='Pendiente')
        self.assertFalse(self.admin.is_staff)
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(reverse('usuario-asignar-rol', args=[usuario.pk]), {
            'rol_id': self.rol_docente.pk,
            'motivo': 'Asignación inicial por incidencia',
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        usuario.refresh_from_db()
        self.assertEqual(usuario.rol_id, self.rol_docente.pk)

    def test_editar_usuario_permite_asignar_y_cambiar_rol_y_protege_escalamiento(self):
        """INC-001: Modificar Usuario debe permitir asignar/cambiar rol sin dejarlo nulo ni permitir auto-escalamiento."""
        from .models import AuditoriaUsuario, HistorialRolUsuario

        usuario = Usuario.objects.create_user(
            correo_institucional='editar.rol@unsa.edu.pe', password='Clave1234!', nombres='SinRol')
        rol_jefatura = Rol.objects.get(nombre=Rol.JEFATURA)
        rol_admin = Rol.objects.get(nombre=Rol.ADMINISTRADOR)

        self.client.force_authenticate(user=self.admin)
        url = reverse('usuario-detail', args=[usuario.pk])

        asignacion = self.client.patch(url, {'rol': self.rol_docente.pk}, format='json')
        self.assertEqual(asignacion.status_code, status.HTTP_200_OK)
        usuario.refresh_from_db()
        self.assertEqual(usuario.rol_id, self.rol_docente.pk)
        self.assertTrue(HistorialRolUsuario.objects.filter(
            usuario=usuario, rol_anterior=None, rol_nuevo=self.rol_docente).exists())
        self.assertTrue(AuditoriaUsuario.objects.filter(
            usuario_afectado=usuario, accion='CAMBIAR_ROL').exists())

        cambio = self.client.patch(url, {'rol': rol_jefatura.pk}, format='json')
        self.assertEqual(cambio.status_code, status.HTTP_200_OK)
        usuario.refresh_from_db()
        self.assertEqual(usuario.rol_id, rol_jefatura.pk)

        nulo = self.client.patch(url, {'rol': None}, format='json')
        self.assertEqual(nulo.status_code, status.HTTP_400_BAD_REQUEST)

        # Un usuario no administrador no puede cambiar su propio rol
        self.client.force_authenticate(user=usuario)
        escalamiento = self.client.patch(url, {'rol': rol_admin.pk}, format='json')
        self.assertEqual(escalamiento.status_code, status.HTTP_403_FORBIDDEN)
        usuario.refresh_from_db()
        self.assertEqual(usuario.rol_id, rol_jefatura.pk)

    def test_administrador_no_staff_puede_ver_auditoria(self):
        """Administrador por rol (sin is_staff) también debe acceder a /auditoria/."""
        docente = Usuario.objects.create_user(
            correo_institucional='doc.audit@unsa.edu.pe', password='x' * 8,
            nombres='Doc', rol=self.rol_docente)
        url = reverse('auditoria-list')

        self.client.force_authenticate(user=docente)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        self.assertFalse(self.admin.is_staff)
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)
