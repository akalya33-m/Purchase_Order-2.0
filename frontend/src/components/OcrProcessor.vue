<template>
  <div class="card">
    <h2>Upload Invoice / Hand-written Order Slip</h2>
    <div class="upload-section">
      <input type="file" @change="onFileSelected" accept="image/*" />
      <button :disabled="!selectedFile || loading" @click="uploadImage">
        {{ loading ? 'Processing OCR...' : 'Scan Image' }}
      </button>
    </div>

    <div v-if="previewUrl" class="image-preview">
      <h3>Image Preview</h3>
      <img :src="previewUrl" alt="Order Slip Preview" width="300" />
    </div>

    <div v-if="error" class="error-msg">
      {{ error }}
    </div>
  </div>
</template>

<script>
export default {
  name: 'OcrProcessor',
  emits: ['scan-complete'],
  data() {
    return {
      selectedFile: null,
      previewUrl: null,
      loading: false,
      error: null
    }
  },
  methods: {
    onFileSelected(event) {
      this.selectedFile = event.target.files[0];
      if (this.selectedFile) {
        this.previewUrl = URL.createObjectURL(this.selectedFile);
      }
    },
    async uploadImage() {
      if (!this.selectedFile) return;

      this.loading = true;
      this.error = null;
      const formData = new FormData();
      formData.append('file', this.selectedFile);

      try {
        const response = await fetch('/api/ocr/scan', {
          method: 'POST',
          body: formData
        });

        if (!response.ok) {
          throw new Error('Failed to extract text from OCR backend');
        }

        const data = await response.json();
        this.$emit('scan-complete', data.extracted_items || []);
      } catch (err) {
        this.error = err.message;
      } finally {
        this.loading = false;
      }
    }
  }
}
</script>

<style scoped>
.upload-section {
  display: flex;
  gap: 15px;
  align-items: center;
  margin-bottom: 20px;
}
.image-preview {
  margin-top: 15px;
}
.error-msg {
  color: red;
  margin-top: 10px;
}
button {
  padding: 10px 20px;
  background: #28a745;
  color: white;
  border: none;
  cursor: pointer;
  border-radius: 4px;
}
button:disabled {
  background: #ccc;
}
</style>