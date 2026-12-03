import vue from 'eslint-plugin-vue'
import globals from 'globals'

export default [
  ...vue.configs['flat/base'],
  {
    files: ['src/**/*.{js,vue}'],
    languageOptions: {
      ecmaVersion: 'latest',
      globals: globals.browser,
    },
    rules: {
      'no-undef': 'error',
      'no-unreachable': 'error',
      'no-async-promise-executor': 'error',
    },
  },
]
