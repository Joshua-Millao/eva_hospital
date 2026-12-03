async function renovarAccessToken() {
    try {
        const respuesta = await fetch('/api/token/refresh/', {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({})
        });

        if (!respuesta.ok) {
            localStorage.removeItem('access_token');
            return null;
        }

        const datos = await respuesta.json();
        if (datos.access) {
            localStorage.setItem('access_token', datos.access);
            return datos.access;
        }
        return null;
    } catch (error) {
        console.error('Error renovando token:', error);
        return null;
    }
}

async function fetchConAuth(url, opciones = {}) {
    let access = localStorage.getItem('access_token');

    // Si el usuario reabrió el navegador y no tiene access en storage, lo renueva con la cookie persistente
    if (!access) {
        access = await renovarAccessToken();
        if (!access) {
            window.location.href = '/';
            return null;
        }
    }

    const headers = {
        ...(opciones.headers || {}),
        'Authorization': `Bearer ${access}`
    };

    let respuesta = await fetch(url, {
        ...opciones,
        credentials: 'same-origin',
        headers
    });

    // Si el Access Token venció (401), intenta renovarlo 1 vez con el Refresh Token
    if (respuesta.status === 401) {
        const nuevoAccess = await renovarAccessToken();
        if (!nuevoAccess) {
            window.location.href = '/';
            return null;
        }

        respuesta = await fetch(url, {
            ...opciones,
            credentials: 'same-origin',
            headers: {
                ...(opciones.headers || {}),
                'Authorization': `Bearer ${nuevoAccess}`
            }
        });

        if (respuesta.status === 401) {
            localStorage.removeItem('access_token');
            window.location.href = '/';
            return null;
        }
    }

    return respuesta;
}

async function cerrarSesion() {
    const access = localStorage.getItem('access_token');
    const headers = { 'Content-Type': 'application/json' };
    if (access) {
        headers['Authorization'] = `Bearer ${access}`;
    }

    try {
        await fetch('/api/logout/', {
            method: 'POST',
            credentials: 'same-origin',
            headers,
            body: JSON.stringify({})
        });
    } catch (error) {
        console.error('Error al cerrar sesión:', error);
    } finally {
        localStorage.removeItem('access_token');
        sessionStorage.removeItem('token');
        window.location.href = '/';
    }
}