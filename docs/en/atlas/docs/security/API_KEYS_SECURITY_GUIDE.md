> English translation and privacy-reviewed derivative of an archived manual. Historical technical claims have not been revalidated for this release. Public maintainer: **Ganador1**.

<a id="-guía-de-seguridad-gestión-de-api-keys-en-axiom-atlas"></a>
# 🔐 Security Guide: API Key Management in AXIOM Atlas

**Last updated:** 9 of October, 2025
**Security Level:** Production
**Encryption:** Fernet (AES-128)

---

<a id="-tabla-de-contenidos"></a>
## 📋 Table of Contents

1. [Introduction](#introducción)
2. [Security System](#sistema-de-seguridad)
3. [Installation](#instalación)
4. [API Keys Configuration](#configuración-de-api-keys)
5. [Advanced Usage](#uso-avanzado)
6. [Best Practices](#mejores-prácticas)
7. [Troubleshooting](#troubleshooting)
8. [References](#referencias)

---

<a id="-introducción"></a>
## 🎯 Introduction

<a id="por-qué-usar-el-sistema-de-seguridad-integrado"></a>
### Why use the integrated security system?

❌ **Insecure method (NOT recommended):**
```bash
# Almacenar en texto plano en .env
HUGGINGFACE_API_KEY=hf_xxxxxxxxxxxxx  # ⚠️ INSEGURO
```

✅ **Secure method (RECOMMENDED):**
```bash
# API key cifrada con Fernet (AES-128)
python scripts/security/manage_api_keys.py set HUGGINGFACE hf_xxxxxxxxxxxxx
# ✅ Almacenada cifrada en .api_keys.enc
```

<a id="ventajas-del-sistema-seguro"></a>
### Advantages of the Secure System

| Feature | .env (plain text) | Secure System |
|---------------|-------------------|----------------|
| **Encryption** | ❌ No | ✅ Fernet (AES-128) |
| **Restrictive permissions** | ⚠️ Manual | ✅ Automatic (600) |
| **Key rotation** | ❌ No | ✅ Yes |
| **Audit log** | ❌ No | ✅ Yes |
| **Secure fallback** | ❌ No | ✅ Yes |
| **Centralized management** | ❌ No | ✅ Integrated CLI |
| **Git-safe** | ⚠️ Requires .gitignore | ✅ By design |

---

<a id="-sistema-de-seguridad"></a>
## 🏗️ Security System

<a id="arquitectura"></a>
### Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Aplicación                            │
│  ┌────────────────────────────────────────────────────┐ │
│  │  Hugging Face Provider                             │ │
│  │  ┌──────────────────────────────────────────────┐  │ │
│  │  │  APIKeysManager.get_api_key("HUGGINGFACE")   │  │ │
│  │  └────────────────────┬─────────────────────────┘  │ │
│  └───────────────────────┼────────────────────────────┘ │
└────────────────────────────┼─────────────────────────────┘
                             │
                ┌────────────▼────────────┐
                │   APIKeysManager        │
                │  ┌──────────────────┐   │
                │  │ 1. Check cache   │   │
                │  │ 2. Check file    │   │
                │  │ 3. Check ENV     │   │
                │  └──────────────────┘   │
                └────────────┬────────────┘
                             │
            ┌────────────────┴────────────────┐
            │                                 │
      ┌─────▼──────┐                  ┌──────▼─────┐
      │ .api_keys  │                  │    ENV     │
      │  .enc      │                  │  FALLBACK  │
      │ (cifrado)  │                  │            │
      └────────────┘                  └────────────┘
            │
     ┌──────▼──────┐
     │  Secrets    │
     │  Manager    │
     │  (Fernet)   │
     └─────────────┘
           │
     ┌─────▼──────┐
     │ .secrets   │
     │   .key     │
     │  (600)     │
     └────────────┘
```

<a id="componentes"></a>
### Components

1. **SecretsManager** ([`app/config/secrets_manager.py`](../../../../../atlas/app/config/secrets_manager.py))
   - Fernet encryption (AES-128)
   - Key management
   - Key rotation

2. **APIKeysManager** ([`app/config/api_keys_manager.py`](../../../../../atlas/app/config/api_keys_manager.py))
   - Centralized API key management
   - Encrypted storage
   - Fallback to ENV

3. **CLI Manager** (`scripts/security/manage_api_keys.py` (historical resource not included))
   - Command-line interface
   - Interactive management
   - Import/export

---

<a id="-instalación"></a>
## 💻 Installation

<a id="requisitos"></a>
### Requirements

```bash
# Instalar dependencias de seguridad
pip install cryptography rich

# Verificar instalación
python -c "from cryptography.fernet import Fernet; print('✅ Cryptography OK')"
```

<a id="inicialización"></a>
### Initialization

```bash
# Inicializar sistema de seguridad
python scripts/security/manage_api_keys.py stats

# Salida esperada:
# 🔐 Secrets Manager inicializado: .secrets.key
# 📊 Estadísticas del Gestor de API Keys
# ...
```

This automatically creates:
- `.secrets.key` - Master encryption key (permissions 600)
- `.api_keys.enc` - Encrypted API key storage (created when saving the first key)

---

<a id="-configuración-de-api-keys"></a>
## 🔑 API Keys Configuration

<a id="opción-1-cli-interactiva-recomendado"></a>
### Option 1: Interactive CLI (Recommended)

<a id="configurar-api-key"></a>
#### Configure API Key

```bash
# Configurar Hugging Face
python scripts/security/manage_api_keys.py set HUGGINGFACE hf_xxxxxxxxxxxxx

# Configurar OpenAI
python scripts/security/manage_api_keys.py set OPENAI sk-xxxxxxxxxxxxxxx

# Configurar Groq
python scripts/security/manage_api_keys.py set GROQ gsk_xxxxxxxxxxxx
```

<a id="listar-proveedores"></a>
#### List Providers

```bash
python scripts/security/manage_api_keys.py list
```

Output:
```
┏━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━┓
┃ Proveedor    ┃ Estado ┃ API Key (masked) ┃ Fuente    ┃
┡━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━┩
│ HUGGINGFACE  │   ✅   │ hf_xxxxx...xxxx  │ encrypted │
│ OPENAI       │   ✅   │ sk-proj_...xxxx  │ encrypted │
│ GROQ         │   ✅   │ gsk_xxxx...xxxx  │ encrypted │
│ ANTHROPIC    │   ❌   │ -                │ -         │
│ TOGETHER     │   ❌   │ -                │ -         │
...
```

<a id="ver-api-key-específica"></a>
#### View Specific API Key

```bash
python scripts/security/manage_api_keys.py get HUGGINGFACE
```

<a id="eliminar-api-key"></a>
#### Delete API Key

```bash
python scripts/security/manage_api_keys.py remove OPENAI
```

<a id="opción-2-importar-desde-variables-de-entorno"></a>
### Option 2: Import from Environment Variables

If you already have API keys in environment variables:

```bash
# 1. Configurar variables de entorno
export HUGGINGFACE_API_KEY=hf_xxxxxxxxxxxxx
export OPENAI_API_KEY=sk-xxxxxxxxxxxxxxx
export GROQ_API_KEY=gsk_xxxxxxxxxxxx

# 2. Importar todas a almacenamiento seguro
python scripts/security/manage_api_keys.py import

# Salida:
# 📥 Importando API keys desde variables de entorno...
# 📥 Importada API key para HUGGINGFACE desde HUGGINGFACE_API_KEY
# 📥 Importada API key para OPENAI desde OPENAI_API_KEY
# 📥 Importada API key para GROQ desde GROQ_API_KEY
# ✅ Importadas 3 API keys exitosamente
```

<a id="opción-3-programáticamente"></a>
### Option 3: Programmatically

```python
from app.config.api_keys_manager import get_api_keys_manager

# Obtener instancia del manager
manager = get_api_keys_manager()

# Configurar API key
manager.set_api_key("HUGGINGFACE", "hf_xxxxxxxxxxxxx", save=True)

# Obtener API key
api_key = manager.get_api_key("HUGGINGFACE")
print(f"API Key: {api_key[:10]}...")

# Verificar si existe
if manager.has_api_key("OPENAI"):
    print("✅ OpenAI configurado")
```

---

<a id="-uso-avanzado"></a>
## 🚀 Advanced Usage

<a id="exportar-configuración"></a>
### Export Configuration

```bash
# Generar .env.example con template
python scripts/security/manage_api_keys.py export

# Especificar archivo de salida
python scripts/security/manage_api_keys.py export -o .env.production
```

Generates:
```bash
# API Keys Configuration for AXIOM Atlas
# Copy this file to .env and fill in your actual API keys

# ============================================================
# CLOUD AI PROVIDERS
# ============================================================

# ✅ Configured
HUGGINGFACE_API_KEY=your_huggingface_api_key_here

# ❌ Not configured
# OPENAI_API_KEY=your_openai_api_key_here

...
```

<a id="rotar-clave-de-cifrado"></a>
### Rotate Encryption Key

⚠️ **WARNING:** This operation decrypts and re-encrypts all API keys.

```bash
python scripts/security/manage_api_keys.py rotate

# Con contraseña personalizada
python scripts/security/manage_api_keys.py rotate
# Prompt: Nueva contraseña (vacío para clave aleatoria): mi-password-segura
```

<a id="ver-estadísticas"></a>
### View Statistics

```bash
python scripts/security/manage_api_keys.py stats
```

Output:
```
📊 Estadísticas del Gestor de API Keys

 Total de proveedores        10
 Proveedores configurados    3 ✅
 Proveedores sin configurar  7 ❌
 Archivo de almacenamiento   .api_keys.enc
 Archivo existe              ✅
 Fallback a ENV habilitado   ✅
```

<a id="usar-en-código"></a>
### Use in Code

```python
from app.config.api_keys_manager import get_api_key

# Función de conveniencia
api_key = get_api_key("HUGGINGFACE")

# Usar en provider
from app.services.llm_providers.huggingface_provider import HuggingFaceProvider

# Automáticamente usa el sistema seguro
provider = HuggingFaceProvider()
# Busca en: almacenamiento cifrado → ENV → falla
```

---

<a id="-mejores-prácticas"></a>
## 🛡️ Best Practices

<a id="seguridad"></a>
### Security

1. **Never commit sensitive files**
   ```gitignore
   # .gitignore
   .secrets.key        # ✅ Encryption key
   .api_keys.enc       # ✅ Encrypted API keys
   .env                # ✅ Environment variables
   .env.local          # ✅ Local ENV
   ```

2. **Restrictive permissions**
   ```bash
   # Automatic, but verify
   ls -la .secrets.key  # should be: -rw------- (600)
   ls -la .api_keys.enc # should be: -rw------- (600)
   ```

3. **Periodic key rotation**
   ```bash
   # Every 90 days (recommended)
   python scripts/security/manage_api_keys.py rotate
   ```

4. **Secure backup**
   ```bash
   # Backup of master key (store offline)
   cp .secrets.key .secrets.key.backup

   # Encrypt with GPG (optional)
   gpg --symmetric --cipher-algo AES256 .secrets.key.backup
   ```

<a id="desarrollo"></a>
### Development

1. **Local development**
   ```bash
   # Use environment variables for development
   export HUGGINGFACE_API_KEY=hf_dev_key

   # In production, import to secure system
   python scripts/security/manage_api_keys.py import
   ```

2. **CI/CD**
   ```yaml
   # GitHub Actions example
   env:
     HUGGINGFACE_API_KEY: ${{ secrets.HUGGINGFACE_API_KEY }}
     OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}

   # In the job, import to secure system
   - name: Import API Keys
     run: python scripts/security/manage_api_keys.py import
   ```

3. **Testing**
   ```python
   # tests/conftest.py
   import pytest
   from app.config.api_keys_manager import get_api_keys_manager

   @pytest.fixture
   def mock_api_keys():
       manager = get_api_keys_manager()
       manager.set_api_key("HUGGINGFACE", "hf_test_key", save=False)
       yield manager
       # Cleanup
       manager.remove_api_key("HUGGINGFACE", save=False)
   ```

<a id="producción"></a>
### Production

1. **Production server**
   ```bash
   # 1. Copy master key
   scp .secrets.key user@server:/path/to/atlas/

   # 2. Copy encrypted API keys
   scp .api_keys.enc user@server:/path/to/atlas/

   # 3. Or import from secure ENV
   ssh user@server "cd /path/to/atlas && python scripts/security/manage_api_keys.py import"
   ```

2. **Docker**
   ```dockerfile
   # Dockerfile
   FROM python:3.13

   # Copy security files
   COPY .secrets.key /app/
   COPY .api_keys.enc /app/

   # Permissions
   RUN chmod 600 /app/.secrets.key
   RUN chmod 600 /app/.api_keys.enc
   ```

3. **Kubernetes**
   ```yaml
   # kubernetes-secret.yaml
   apiVersion: v1
   kind: Secret
   metadata:
     name: axiom-api-keys
   type: Opaque
   data:
     secrets-key: <base64-encoded-.secrets.key>
     api-keys-enc: <base64-encoded-.api_keys.enc>
   ```

---

<a id="-troubleshooting"></a>
## 🐛 Troubleshooting

<a id="error-cipher-no-inicializado"></a>
### Error: "Cipher not initialized"

**Cause:** File `.secrets.key` not found or corrupted

**Solution:**
```bash
# Eliminar archivo corrupto
rm .secrets.key

# Re-inicializar
python scripts/security/manage_api_keys.py stats

# Re-importar API keys
python scripts/security/manage_api_keys.py import
```

<a id="error-no-se-encontró-api-key"></a>
### Error: "API key not found"

**Cause:** API key not configured

**Solution:**
```bash
# Verificar estado
python scripts/security/manage_api_keys.py list

# Configurar API key
python scripts/security/manage_api_keys.py set HUGGINGFACE hf_xxxxxxxxxxxxx
```

<a id="error-invalid-encrypted-data-or-key"></a>
### Error: "Invalid encrypted data or key"

**Cause:** Encryption key changed after encryption

**Solution:**
```bash
# Restaurar backup de clave
cp .secrets.key.backup .secrets.key

# O re-configurar todas las API keys
python scripts/security/manage_api_keys.py remove HUGGINGFACE -y
python scripts/security/manage_api_keys.py set HUGGINGFACE hf_xxxxxxxxxxxxx
```

<a id="provider-no-usa-api-key-cifrada"></a>
### Provider does not use encrypted API key

**Cause:** Provider not updated

**Solution:**
```python
# Verificar que el provider busca en APIKeysManager
from app.services.llm_providers.huggingface_provider import HuggingFaceProvider

provider = HuggingFaceProvider()

# Debe mostrar:
# 🔐 Usando API key desde almacenamiento seguro cifrado
```

---

<a id="-referencias"></a>
## 📚 References

<a id="archivos-del-sistema"></a>
### System Files

| File | Description | Permissions |
|---------|-------------|----------|
| `.secrets.key` | Fernet master encryption key | 600 |
| `.api_keys.enc` | Encrypted API keys | 600 |
| `app/config/secrets_manager.py` | Secrets manager with Fernet | - |
| `app/config/api_keys_manager.py` | API keys manager | - |
| `scripts/security/manage_api_keys.py` | Management CLI | 755 |

<a id="proveedores-soportados"></a>
### Supported Providers

```python
SUPPORTED_PROVIDERS = [
    "HUGGINGFACE",    # Hugging Face Inference API
    "OPENAI",         # OpenAI GPT-4, etc.
    "ANTHROPIC",      # Claude, etc.
    "GROQ",           # Groq ultra-fast inference
    "TOGETHER",       # Together AI
    "COHERE",         # Cohere models
    "REPLICATE",      # Replicate models
    "GOOGLE_AI",      # Google AI (Gemini, etc.)
    "AWS_BEDROCK",    # AWS Bedrock
    "AZURE_OPENAI"    # Azure OpenAI Service
]
```

<a id="algoritmos-de-cifrado"></a>
### Encryption Algorithms

- **Fernet** (AES-128 in CBC mode with HMAC-SHA256)
- **PBKDF2** for key derivation from password
- **100,000 iterations** for key derivation
- **Permissions 600** (owner read/write only)

<a id="comandos-cli"></a>
### CLI Commands

```bash
set <provider> <api_key>  # Configurar API key
get <provider>            # Obtener API key (masked)
list                      # Listar proveedores
remove <provider>         # Eliminar API key
import                    # Importar desde ENV
export                    # Exportar a .env.example
stats                     # Estadísticas
rotate                    # Rotar clave de cifrado
test                      # Test de conexión
```

---

<a id="-checklist-de-seguridad"></a>
## ✅ Security Checklist

<a id="desarrollo-1"></a>
### Development

- [ ] `.gitignore` includes `.secrets.key` and `.api_keys.enc`
- [ ] API keys configured with CLI
- [ ] Tests use fixtures with mock API keys
- [ ] No API keys in source code

<a id="staging"></a>
### Staging

- [ ] Master key transferred securely
- [ ] API keys imported from secure ENV
- [ ] Permissions verified (600)
- [ ] Integration tests pass

<a id="producción-1"></a>
### Production

- [ ] Master key backed up (offline)
- [ ] API keys rotated in the last 90 days
- [ ] Access monitoring configured
- [ ] Recovery plan documented

---

<a id="-resumen"></a>
## 🎯 Summary

<a id="flujo-de-trabajo-recomendado"></a>
### Recommended Workflow

```bash
# 1. Inicializar
python scripts/security/manage_api_keys.py stats

# 2. Configurar API keys
python scripts/security/manage_api_keys.py set HUGGINGFACE hf_xxxxxxxxxxxxx

# 3. Verificar
python scripts/security/manage_api_keys.py list

# 4. Usar en aplicación
python examples/huggingface_multiagent_demo.py
```

<a id="ventajas"></a>
### Advantages

✅ Enterprise-grade encryption (AES-128)
✅ Centralized management with CLI
✅ Automatic fallback to ENV
✅ Simple key rotation
✅ Git-safe by design
✅ Automatic permissions (600)
✅ Backup and recovery
✅ Integrated audit log

---

**🔐 Your API key infrastructure is now professionally secured!**

*Last updated: 9 of October, 2025*
