/* Envoltorio de fetch con avisos amigables y corte ante sesión vencida.
 * No usa innerHTML: todo el texto se inserta con textContent.
 */
(function (global) {
    'use strict';

    var estado = {
        sesionVencida: false,
        avisoRed: false
    };

    function urlLogin() {
        var actual = global.location.pathname + global.location.search;
        return '/accounts/login/?next=' + encodeURIComponent(actual);
    }

    function quitarAviso() {
        var anterior = document.getElementById('aviso-fetch-seguro');
        if (anterior) {
            anterior.remove();
        }
    }

    function mostrarAviso(tipo, mensaje, conEnlace) {
        quitarAviso();

        var caja = document.createElement('div');
        caja.id = 'aviso-fetch-seguro';
        caja.className = 'aviso-fetch aviso-fetch--' + tipo;
        caja.dataset.tipo = tipo;
        caja.setAttribute('role', 'status');
        caja.setAttribute('aria-live', 'polite');

        var texto = document.createElement('span');
        texto.textContent = mensaje;
        caja.appendChild(texto);

        if (conEnlace) {
            var enlace = document.createElement('a');
            enlace.href = urlLogin();
            enlace.textContent = 'Iniciar sesión';
            caja.appendChild(enlace);
        }

        var cerrar = document.createElement('button');
        cerrar.type = 'button';
        cerrar.className = 'aviso-fetch-cerrar';
        cerrar.textContent = 'Cerrar';
        cerrar.addEventListener('click', quitarAviso);
        caja.appendChild(cerrar);

        document.body.appendChild(caja);
    }

    function esRedireccionAlLogin(respuesta) {
        if (!respuesta.redirected || !respuesta.url) {
            return false;
        }
        try {
            return new URL(respuesta.url).pathname.indexOf('/accounts/login/') === 0;
        } catch (error) {
            return false;
        }
    }

    function errorConCodigo(mensaje, codigo) {
        var error = new Error(mensaje);
        error.codigo = codigo;
        return error;
    }

    async function fetchSeguro(input, opciones) {
        if (estado.sesionVencida) {
            throw errorConCodigo('La sesión venció.', 'sesion');
        }

        var respuesta;
        try {
            respuesta = await global.fetch(input, opciones);
        } catch (error) {
            if (!estado.avisoRed) {
                mostrarAviso(
                    'red',
                    'Sin conexión; reintentaremos en unos segundos',
                    false
                );
                estado.avisoRed = true;
            }
            throw errorConCodigo('Sin conexión.', 'red');
        }

        if (estado.avisoRed) {
            estado.avisoRed = false;
            var avisoRed = document.getElementById('aviso-fetch-seguro');
            if (avisoRed && avisoRed.dataset.tipo === 'red') {
                avisoRed.remove();
            }
        }

        if (respuesta.status === 401 || esRedireccionAlLogin(respuesta)) {
            estado.sesionVencida = true;
            mostrarAviso(
                'sesion',
                'Tu sesión venció. Iniciá sesión de nuevo',
                true
            );
            throw errorConCodigo('La sesión venció.', 'sesion');
        }

        if (respuesta.status === 500) {
            var codigo = '';
            try {
                var datos = await respuesta.clone().json();
                if (datos && datos.codigo_error) {
                    codigo = String(datos.codigo_error);
                }
            } catch (error) {
                codigo = '';
            }
            mostrarAviso(
                'servidor',
                'Algo falló.' + (codigo ? ' Código ' + codigo + '.' : ''),
                false
            );
            var errorServidor = errorConCodigo('Error del servidor.', 'servidor');
            errorServidor.codigoError = codigo;
            throw errorServidor;
        }

        return respuesta;
    }

    fetchSeguro.sesionVencida = function () {
        return estado.sesionVencida;
    };

    global.fetchSeguro = fetchSeguro;
})(window);
