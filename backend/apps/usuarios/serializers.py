"""
Serializers del modulo de usuarios.

Traducen los modelos de usuarios y estructura academica a JSON y validan la
entrada de la API. Hay un serializer distinto por operacion porque las reglas
cambian: al crear se exige contrasena, al editar no; al listar se devuelven
los nombres de rol y facultad ya resueltos para que el frontend no tenga que
hacer llamadas extra.

Serializers:
- RolSerializer, FacultadSerializer, EscuelaProfesionalSerializer,
  DepartamentoAcademicoSerializer: catalogos de solo lectura.
- UsuarioCreateSerializer: alta de usuario, cifra la contrasena.
- UsuarioEditSerializer: edicion administrativa.
- UsuarioListSerializer: listado y detalle, con campos derivados.
- MiPerfilUpdateSerializer: lo que el propio usuario puede cambiar de si
  mismo.
- AsignarRolSerializer: cambio de rol con motivo.
- HistorialRolSerializer, AuditoriaUsuarioSerializer: lectura de bitacoras.

Validacion transversal: _validate_escuela_departamento_facultad comprueba que
la escuela y el departamento pertenezcan a la facultad elegida.

Conecta con:
- apps/usuarios/models.py: modelos que serializa.
- apps/usuarios/views.py: vistas que los usan.
"""
from rest_framework import serializers

from .models import (
    AuditoriaUsuario,
    DepartamentoAcademico,
    EscuelaProfesional,
    Facultad,
    HistorialRolUsuario,
    Rol,
    Usuario,
)


class RolSerializer(serializers.ModelSerializer):
    class Meta:
        model = Rol
        fields = ['id', 'nombre', 'descripcion', 'activo']


class FacultadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Facultad
        fields = ['id', 'nombre', 'codigo']


class EscuelaProfesionalSerializer(serializers.ModelSerializer):
    class Meta:
        model = EscuelaProfesional
        fields = ['id', 'nombre', 'codigo', 'facultad']


class DepartamentoAcademicoSerializer(serializers.ModelSerializer):
    class Meta:
        model = DepartamentoAcademico
        fields = ['id', 'nombre', 'codigo', 'facultad']


def _validate_escuela_departamento_facultad(attrs):
    """Escuela y Departamento deben pertenecer a la Facultad indicada, si se envían."""
    facultad = attrs.get('facultad')
    escuela = attrs.get('escuela')
    departamento = attrs.get('departamento')

    if escuela and facultad and escuela.facultad_id != facultad.pk:
        raise serializers.ValidationError(
            {'escuela': 'La escuela profesional no pertenece a la facultad seleccionada.'})
    if departamento and facultad and departamento.facultad_id != facultad.pk:
        raise serializers.ValidationError(
            {'departamento': 'El departamento académico no pertenece a la facultad seleccionada.'})
    return attrs


class UsuarioCreateSerializer(serializers.ModelSerializer):
    # Opcional: si el Administrador no la indica (alta manual o importación
    # desde Excel), la contraseña inicial es el correo institucional y cada
    # usuario la cambia luego desde Configuración.
    password = serializers.CharField(write_only=True, min_length=8, required=False, allow_blank=True)
    rol = serializers.PrimaryKeyRelatedField(
        queryset=Rol.objects.filter(activo=True),
        required=True,
        allow_null=False,
        error_messages={
            'required': 'El rol es obligatorio.',
            'null': 'Debe asignar un rol válido al usuario.',
        },
    )

    class Meta:
        model = Usuario
        fields = [
            'id', 'nombres', 'apellidos', 'correo_institucional',
            'password', 'celular', 'rol', 'facultad',
            'escuela', 'departamento', 'estado',
        ]

    def validate(self, attrs):
        return _validate_escuela_departamento_facultad(attrs)

    def create(self, validated_data):
        password = validated_data.pop('password', '') or validated_data['correo_institucional']
        usuario = Usuario(**validated_data)
        usuario.set_password(password)
        # La contraseña la conoce quien la creó (por defecto, el correo): se cambia al entrar.
        usuario.debe_cambiar_password = True
        usuario.save()
        return usuario


class UsuarioEditSerializer(serializers.ModelSerializer):
    rol = serializers.PrimaryKeyRelatedField(
        queryset=Rol.objects.filter(activo=True),
        required=False,
        allow_null=False,
        error_messages={
            'null': 'Debe asignar un rol válido al usuario.',
        },
    )

    class Meta:
        model = Usuario
        fields = [
            'id', 'nombres', 'apellidos', 'celular',
            'rol', 'facultad', 'escuela', 'departamento', 'estado',
        ]

    def validate(self, attrs):
        merged = {
            'facultad': self.instance.facultad if self.instance else None,
            'escuela': self.instance.escuela if self.instance else None,
            'departamento': self.instance.departamento if self.instance else None,
        }
        merged.update(attrs)
        _validate_escuela_departamento_facultad(merged)
        return attrs


class UsuarioListSerializer(serializers.ModelSerializer):
    rol_nombre = serializers.CharField(source='rol.nombre', read_only=True)
    facultad_nombre = serializers.CharField(source='facultad.nombre', read_only=True)

    class Meta:
        model = Usuario
        fields = [
            'id', 'nombres', 'apellidos', 'correo_institucional',
            'celular', 'rol_nombre', 'facultad_nombre', 'estado',
            'firma_digital', 'debe_cambiar_password', 'created_at',
        ]


class UsuarioDetailSerializer(UsuarioListSerializer):
    """Detalle de un usuario: trae los ids que el formulario de edicion precarga (BUG-020)."""
    escuela_nombre = serializers.CharField(source='escuela.nombre', read_only=True, default=None)
    departamento_nombre = serializers.CharField(source='departamento.nombre', read_only=True, default=None)

    class Meta(UsuarioListSerializer.Meta):
        fields = UsuarioListSerializer.Meta.fields + [
            'rol', 'facultad', 'escuela', 'escuela_nombre', 'departamento', 'departamento_nombre',
        ]


class AsignarRolSerializer(serializers.Serializer):
    rol_id = serializers.PrimaryKeyRelatedField(queryset=Rol.objects.filter(activo=True))
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True)


class HistorialRolSerializer(serializers.ModelSerializer):
    cambiado_por_nombre  = serializers.CharField(source='cambiado_por.nombres', read_only=True)
    rol_anterior_nombre  = serializers.CharField(source='rol_anterior.nombre', read_only=True)
    rol_nuevo_nombre     = serializers.CharField(source='rol_nuevo.nombre', read_only=True)

    class Meta:
        model = HistorialRolUsuario
        fields = [
            'id', 'cambiado_por_nombre',
            'rol_anterior_nombre', 'rol_nuevo_nombre',
            'motivo', 'created_at',
        ]


class MiPerfilUpdateSerializer(serializers.ModelSerializer):
    """Serializer para que el usuario edite su propio perfil. No expone el campo estado."""
    class Meta:
        model = Usuario
        fields = ['id', 'nombres', 'apellidos', 'celular', 'facultad', 'escuela', 'departamento', 'firma_digital']

    def validate_celular(self, value):
        if value:
            digitos = value.strip()
            if not digitos.isdigit() or len(digitos) != 9:
                raise serializers.ValidationError(
                    'El celular debe tener exactamente 9 dígitos numéricos.')
        return value


class CambiarPasswordSerializer(serializers.Serializer):
    password_actual = serializers.CharField(write_only=True)
    password_nueva = serializers.CharField(write_only=True, min_length=8)

    def validate_password_actual(self, value):
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError('La contraseña actual no es correcta.')
        return value

    def validate_password_nueva(self, value):
        from django.contrib.auth.password_validation import validate_password
        validate_password(value, self.context['request'].user)
        return value


class AuditoriaUsuarioSerializer(serializers.ModelSerializer):
    ejecutado_por_nombre     = serializers.CharField(source='ejecutado_por.nombres', read_only=True)
    usuario_afectado_nombre  = serializers.CharField(source='usuario_afectado.nombres', read_only=True)

    class Meta:
        model = AuditoriaUsuario
        fields = [
            'id', 'ejecutado_por_nombre', 'usuario_afectado_nombre',
            'accion', 'detalle', 'ip_address', 'created_at',
        ]
